"""RAG compartido sobre ChromaDB. Colecciones (ver scripts/ingest.py):

- "centros_amigables" → Directorio de Centros Amigables (PDF 172 p.)        → EVALUADOR
- "conapo_tefa"       → TEFA municipal 2023 dividida (municipio/región/estado/nacional)
                        + metodología CONAPO (scripts/dividir_dataset_rag.py)        → EVALUADOR
- "programas"         → catálogo verificado datos/fundacion/programas.jsonl  → EXPERTO
                        (la herramienta del Experto es search_programs, en tools/fundacion.py)

Los imports pesados (chromadb, sentence-transformers) son perezosos para que `adk web`
cargue aunque todavía no hayan indexado nada.
"""

import os
import unicodedata
from functools import lru_cache

from ..config import CHROMA_DIR
from ..seguridad import neutralizar, registrar_alerta

MODELO_EMB_LOCAL = "intfloat/multilingual-e5-small"


ENTIDADES = ["Aguascalientes", "Baja California Sur", "Baja California", "Campeche", "Chiapas",
             "Chihuahua", "Ciudad de México", "Coahuila", "Colima", "Durango", "Guanajuato",
             "Guerrero", "Hidalgo", "Jalisco", "Estado de México", "Michoacán", "Morelos", "Nayarit",
             "Nuevo León", "Oaxaca", "Puebla", "Querétaro", "Quintana Roo", "San Luis Potosí",
             "Sinaloa", "Sonora", "Tabasco", "Tamaulipas", "Tlaxcala", "Veracruz", "Yucatán",
             "Zacatecas"]
_ALIAS = {"cdmx": "Ciudad de México", "distrito federal": "Ciudad de México",
          "edomex": "Estado de México", "mexico": "Estado de México",
          "coahuila de zaragoza": "Coahuila", "michoacan de ocampo": "Michoacán",
          "veracruz de ignacio de la llave": "Veracruz"}


def _sin_acentos(t: str) -> str:
    t = unicodedata.normalize("NFKD", t.lower())
    return " ".join("".join(c for c in t if not unicodedata.combining(c)).split())


def estado_canonico(texto: str) -> str:
    """Nombre oficial de la entidad ("oaxaca" → "Oaxaca", "CDMX" → "Ciudad de México"); "" si no."""
    n = _sin_acentos(texto)
    if n in _ALIAS:
        return _ALIAS[n]
    for e in ENTIDADES:   # orden: "Baja California Sur" antes que "Baja California"
        if _sin_acentos(e) == n:
            return e
    return ""


def detectar_estado(texto: str) -> str:
    """Primera entidad mencionada en un texto (para etiquetar páginas del directorio)."""
    n = _sin_acentos(texto)
    hallazgos = [(n.find(_sin_acentos(e)), -len(e), e) for e in ENTIDADES if _sin_acentos(e) in n]
    hallazgos += [(n.find(a), -len(a), e) for a, e in _ALIAS.items() if len(a) > 6 and a in n]
    return min(hallazgos)[2] if hallazgos else ""   # el más temprano; si empatan, el más largo


class RagNoDisponible(Exception):
    """Faltan dependencias o la colección no está indexada."""


@lru_cache(maxsize=1)
def _cliente():
    import chromadb
    return chromadb.PersistentClient(path=str(CHROMA_DIR))


@lru_cache(maxsize=1)
def _embedder():
    if os.getenv("EMBEDDINGS", "local") != "local":
        raise NotImplementedError("TODO: embeddings de Gemini (ver Lab 6)")
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(MODELO_EMB_LOCAL)


def embed(textos: list[str], es_consulta: bool) -> list[list[float]]:
    pref = "query: " if es_consulta else "passage: "   # convención de e5
    return _embedder().encode([pref + t for t in textos], normalize_embeddings=True).tolist()


def buscar(coleccion: str, consulta: str, k: int = 5, filtro: dict | None = None) -> list[dict]:
    """Regresa [{texto, distancia, **metadatos}]. Lanza RagNoDisponible si no se puede buscar."""
    try:
        col = _cliente().get_collection(coleccion)
    except ImportError as e:
        raise RagNoDisponible("faltan chromadb/sentence-transformers (uv pip install -r requirements.txt)") from e
    except Exception as e:
        raise RagNoDisponible(f"la colección {coleccion!r} no existe; corran scripts/ingest.py") from e
    k = max(1, min(int(k), 8))
    r = col.query(query_embeddings=embed([consulta], True), n_results=k, where=filtro or None)
    salida = []
    for doc, meta, dist in zip(r["documents"][0], r["metadatas"][0], r["distances"][0]):
        # Un documento indexado puede traer instrucciones escondidas: se tachan aquí, antes de
        # que el texto llegue al modelo (además del after_tool_callback del agente).
        limpio, hallazgos = neutralizar(doc, max_len=1500)
        registrar_alerta(f"rag:{coleccion}", hallazgos, f"{meta.get('archivo', '')} {meta.get('pagina', '')}")
        fila = {"texto": limpio, "distancia": round(dist, 3), **meta}
        if hallazgos:
            fila["sospechoso"] = True
        salida.append(fila)
    return salida


def buscar_centros_amigables(consulta: str, estado: str = "", k: int = 5) -> dict:
    """Busca en el Directorio de Centros Amigables (servicios de salud para adolescentes del gobierno).

    Úsala para saber si un municipio YA tiene cobertura del gobierno y no duplicar esfuerzos.

    Args:
        consulta: Qué buscar, p. ej. "centro amigable en Ocosingo".
        estado: Estado para filtrar (si se indexó con metadato 'estado'). Vacío = sin filtro.
        k: Número de fragmentos (máximo 8).

    Returns:
        dict con 'resultados': texto, archivo y página. Cita como [archivo, p. N].
    """
    canon = estado_canonico(estado) if estado else ""
    try:
        res = buscar("centros_amigables", consulta, k, {"estado": canon} if canon else None)
        if canon and not res:   # páginas sin estado detectado: reintenta sin filtro
            res = buscar("centros_amigables", f"{consulta} {canon}", k)
    except RagNoDisponible as e:
        return {"status": "error", "mensaje": str(e)}
    return {"status": "ok" if res else "vacio", "resultados": res}


TIPOS_FECUNDIDAD = {"municipio", "region", "estado", "nacional"}


def buscar_fecundidad(consulta: str, estado: str = "", tipo: str = "", k: int = 5) -> dict:
    """Busca contexto sobre fecundidad adolescente (CONAPO, TEFA municipal 2023) en lenguaje natural.

    Úsala para CONTEXTO y explicaciones: cómo está una región o un estado, qué significa "Nivel 4",
    cómo se calculó la TEFA (metodología oficial). Para ORDENAR o comparar municipios usa las
    herramientas MCP (municipios_sin_cobertura, comparar_municipios): aquí los números son texto.

    Args:
        consulta: Pregunta o tema, p. ej. "fecundidad adolescente en la Montaña de Guerrero".
        estado: Entidad para filtrar (p. ej. "Guerrero"). Vacío = todo el país.
        tipo: "municipio" | "region" | "estado" | "nacional" para filtrar la granularidad.
              Vacío = todas (incluye la metodología en PDF).
        k: Número de fragmentos (máximo 8).

    Returns:
        dict con 'resultados': texto y metadatos (tipo, estado, cve_mun, región, nivel_tefa,
        archivo, página si es la metodología). Cita como [CONAPO TEFA 2023] o [archivo, p. N].
    """
    filtros = []
    canon = estado_canonico(estado) if estado else ""
    if estado and not canon:
        return {"status": "error", "mensaje": f"Estado no reconocido: {estado!r}."}
    if canon:
        filtros.append({"estado": canon})
    if tipo:
        if tipo not in TIPOS_FECUNDIDAD:
            return {"status": "error", "mensaje": f"tipo inválido; usa uno de {sorted(TIPOS_FECUNDIDAD)}"}
        filtros.append({"tipo": tipo})
    filtro = filtros[0] if len(filtros) == 1 else ({"$and": filtros} if filtros else None)
    try:
        res = buscar("conapo_tefa", consulta, k, filtro)
    except RagNoDisponible as e:
        return {"status": "error", "mensaje": str(e)}
    return {"status": "ok" if res else "vacio", "resultados": res}
