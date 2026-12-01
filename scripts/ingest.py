"""Indexa documentos en ChromaDB para el RAG.

Uso:
  python scripts/ingest.py programas         datos/fundacion/                  # catálogo verificado (.jsonl)
  python scripts/ingest.py centros_amigables datos/documentos/centros_amigables/  # PDFs
  python scripts/ingest.py conapo_tefa       datos/documentos/conapo_tefa/        # dataset dividido + metodología

Soporta:
  - *.pdf   → fragmentos por página; metadatos: archivo, pagina, estado (entidad detectada en la
              página; si no aparece ninguna se hereda la de la página anterior, porque el
              directorio agrupa los centros por entidad)
  - *.jsonl → un fragmento por registro. Dos formatos:
              · genérico {"id", "texto", "metadatos"} (lo genera scripts/dividir_dataset_rag.py)
              · catálogo de programas (program_id, name, …); metadatos: archivo, program_id, fuente

"""

import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from mexico_vivo.tools.rag import _cliente, detectar_estado, embed  # noqa: E402
from mexico_vivo.seguridad import _CONTROL, detectar  # noqa: E402

TAM, SOLAPE = 1200, 200  # caracteres


def trocear(texto: str) -> list[str]:
    return [texto[i:i + TAM] for i in range(0, max(len(texto), 1), TAM - SOLAPE) if texto[i:i + TAM].strip()]


def _lista(v) -> str:
    return ", ".join(v) if v else "no documentado"


def desde_jsonl(ruta: Path):
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        if not linea.strip():
            continue
        p = json.loads(linea)
        if "texto" in p:   # formato genérico (fragmentos ya divididos)
            yield p["id"], p["texto"], {"archivo": ruta.name, **p.get("metadatos", {})}
            continue
        texto = (f"Programa: {p['name']}\nDescripción: {p['description']}\n"
                 f"Objetivos: {_lista(p.get('objectives'))}\n"
                 f"Población objetivo: {_lista(p.get('target_population'))}\n"
                 f"Canales: {_lista(p.get('delivery_channels'))}\n"
                 f"Participan: {_lista(p.get('documented_participation'))}\n"
                 f"Detalle de fuentes: {' | '.join(s['support'] for s in p.get('sources', []))}")
        meta = {"archivo": ruta.name, "program_id": p["program_id"],
                "fuente": p["sources"][0]["url"] if p.get("sources") else ""}
        yield f"{ruta.stem}-{p['program_id']}", texto, meta


def desde_pdf(ruta: Path, detectar: bool = True):
    import pymupdf4llm

    estado_actual = ""
    for p in pymupdf4llm.to_markdown(str(ruta), page_chunks=True):
        num = p["metadata"].get("page") or p["metadata"].get("page_number")
        # el encabezado de la página manda; si no trae entidad, se hereda la anterior
        if detectar:
            estado_actual = detectar_estado(p["text"][:400]) or estado_actual
        for j, trozo in enumerate(trocear(p["text"])):
            meta = {"archivo": ruta.name, "pagina": num}
            if estado_actual:
                meta["estado"] = estado_actual
            yield f"{ruta.stem}-p{num}-{j}", trozo, meta


def main(coleccion: str, carpeta: Path) -> None:
    col = _cliente().get_or_create_collection(coleccion, metadata={"hnsw:space": "cosine"})
    archivos = sorted(carpeta.glob("*.pdf")) + sorted(carpeta.glob("*.jsonl"))
    if not archivos:
        sys.exit(f"No hay .pdf ni .jsonl en {carpeta}")
    for archivo in archivos:
        # sólo el directorio de Centros Amigables está organizado por entidad
        fragmentos = list(desde_pdf(archivo, detectar=coleccion == "centros_amigables")
                          if archivo.suffix == ".pdf" else desde_jsonl(archivo))
        # Seguridad: quitar caracteres invisibles/de control (texto oculto) y marcar fragmentos con
        # frases de inyección. Se indexan igual (son evidencia) pero llevan sospechoso=True y el
        # texto se tacha al recuperarlo (tools/rag.py).
        marcados = []
        for k, (id_, texto, meta) in enumerate(fragmentos):
            texto = _CONTROL.sub("", texto)   # incluye caracteres de ancho cero y de dirección
            if detectar(texto):
                meta = {**meta, "sospechoso": True}
                marcados.append(id_)
            fragmentos[k] = (id_, texto, meta)
        if marcados:
            print(f"  🚩 {archivo.name}: {len(marcados)} fragmento(s) con posible prompt injection: {marcados[:5]}")
        for i in range(0, len(fragmentos), 64):
            lote = fragmentos[i:i + 64]
            ids, docs, metas = zip(*lote)
            col.upsert(ids=list(ids), documents=list(docs), metadatas=list(metas),
                       embeddings=embed(list(docs), es_consulta=False))
        print(f"  {archivo.name}: {len(fragmentos)} fragmentos")
    print(f"✅ colección '{coleccion}': {col.count()} fragmentos")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], Path(sys.argv[2]))
