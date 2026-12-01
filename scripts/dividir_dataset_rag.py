"""Divide el dataset de CONAPO (TEFA municipal 2023) en fragmentos para el RAG.

Por qué dividirlo así
---------------------
Las cifras para DECIDIR (ranking, puntajes) siguen saliendo por SQL/MCP: un LLM no debe ordenar
2,475 números leídos de fragmentos. El RAG sirve para preguntas en lenguaje natural y contexto
("¿cómo está la Montaña de Guerrero?", "¿qué significa Nivel 4?", "¿cómo se calculó la TEFA?").
Por eso hay cuatro granularidades, cada una con metadatos para filtrar:

  tipo=municipio  (≈2,475) un fragmento por municipio: TEFA, nivel, nacimientos, mujeres 15-19,
                  región, lugar dentro del estado y comparación con la cifra nacional.
  tipo=region     (≈190)   resumen por región CONAPO dentro de cada estado: promedio y los 5 más altos.
  tipo=estado     (32)     resumen por entidad: distribución por nivel y los 10 municipios más altos.
  tipo=nacional   (2)      distribución nacional con los 20 más altos + un fragmento corto de
                           definiciones (niveles, ND, NE).
  + la metodología oficial en PDF (ingest.py la trocea por página: tipo implícito = pdf).

Metadatos: tipo, estado, cve_mun, region, nivel_tefa, tefa (sin None: Chroma no los acepta).

Entrada: datos/publicos.db cargada con datos REALES (preparar_datos_publicos.py sin --demo).
Salida:  datos/documentos/conapo_tefa/conapo_tefa_fragmentos.jsonl (+ copia de la metodología)

Uso:
  python scripts/preparar_datos_publicos.py [--escuelas-demo]
  python scripts/dividir_dataset_rag.py
  python scripts/ingest.py conapo_tefa datos/documentos/conapo_tefa/
"""

import json
import shutil
import sqlite3
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
PUBLICOS = RAIZ / "datos" / "publicos.db"
CRUDOS = RAIZ / "datos" / "crudos"
SALIDA = RAIZ / "datos" / "documentos" / "conapo_tefa"

TEFA_NACIONAL = 50.62   # ENADID 2023, según la nota 4 del archivo de CONAPO
FUENTE = ("CONAPO, Tasa Específica de Fecundidad Adolescente por Municipio 2023 "
          "(con base en INEGI ENR 1990-2023 y proyecciones municipales CONAPO)")
URL = "https://www.gob.mx/conapo/documentos/tasa-especifica-de-fecundidad-adolescente-por-municipio-2023"
ORDEN_NIVEL = ["Nivel 4", "Nivel 3", "Nivel 2", "Nivel 1", "Debajo del valor nacional", "ND"]
DEF_NIVELES = ("Niveles TEFA de CONAPO (cuatro grupos de tamaño similar entre los municipios por encima de "
               f"la cifra nacional de {TEFA_NACIONAL}; rangos observados en el archivo): Nivel 1 ≈ 50.6–58.1, Nivel 2 ≈ 58.1–67.2, Nivel 3 ≈ 67.2–80.0, "
               "Nivel 4 > 80 nacimientos por cada mil mujeres de 15 a 19 años (el más alto). "
               "'Debajo del valor nacional' = TEFA ≤ 50.62. 'ND' = municipio de nueva creación "
               "(2020-2024) sin TEFA disponible. 'NE' en nacimientos = sin registro en Estadísticas Vitales.")


def _f(x, nd="ND"):
    return nd if x is None else f"{x:.1f}"


def _meta(**kw) -> dict:
    return {k: v for k, v in kw.items() if v is not None}


def _lista(filas: list[dict], n: int) -> str:
    return "; ".join(f"{r['municipio']} ({r['cve_mun']}) {_f(r['tef_adolescente'])}" for r in filas[:n])


def fragmentos(filas: list[dict]):
    por_estado: dict[str, list[dict]] = defaultdict(list)
    for r in filas:
        por_estado[r["estado"]].append(r)
    for lst in por_estado.values():
        lst.sort(key=lambda r: (r["tef_adolescente"] is None, -(r["tef_adolescente"] or 0)))

    # ---- municipio
    for edo, lst in por_estado.items():
        con_tefa = [r for r in lst if r["tef_adolescente"] is not None]
        for r in lst:
            t = r["tef_adolescente"]
            if t is None:
                comp = "No tiene TEFA disponible (municipio de nueva creación)."
            else:
                lugar = con_tefa.index(r) + 1
                comp = (f"Es {t / TEFA_NACIONAL:.1f} veces la cifra nacional ({TEFA_NACIONAL}). "
                        f"Ocupa el lugar {lugar} de {len(con_tefa)} municipios de {edo} por TEFA.")
            nac = r["nacimientos_15_19"]
            texto = (f"Municipio {r['municipio']} (clave INEGI {r['cve_mun']}), {edo}, región "
                     f"{r['region'] or 'no especificada'}. En 2023 la Tasa Específica de Fecundidad "
                     f"Adolescente (TEFA) fue {_f(t)} nacimientos por cada mil mujeres de 15 a 19 años "
                     f"({r['nivel_tefa'] or 'sin nivel'}). Nacimientos de madres de 15 a 19 años: "
                     f"{nac if nac is not None else 'NE (sin registro)'}; mujeres de 15 a 19 años: "
                     f"{r['poblacion_15_19'] if r['poblacion_15_19'] is not None else 'ND'}. {comp} "
                     f"Fuente: {FUENTE}.")
            yield (f"mun-{r['cve_mun']}", texto,
                   _meta(tipo="municipio", estado=edo, cve_mun=r["cve_mun"], region=r["region"],
                         nivel_tefa=r["nivel_tefa"], tefa=t, fuente=URL))

    # ---- región (dentro de cada estado)
    for edo, lst in por_estado.items():
        regiones: dict[str, list[dict]] = defaultdict(list)
        for r in lst:
            regiones[r["region"] or "Sin región"].append(r)
        for reg, rs in regiones.items():
            vals = [r["tef_adolescente"] for r in rs if r["tef_adolescente"] is not None]
            niveles = Counter(r["nivel_tefa"] for r in rs)
            texto = (f"Región {reg} de {edo}: {len(rs)} municipios. TEFA promedio "
                     f"{_f(statistics.mean(vals) if vals else None)} (mediana "
                     f"{_f(statistics.median(vals) if vals else None)}; nacional {TEFA_NACIONAL}). "
                     f"Municipios en Nivel 4: {niveles.get('Nivel 4', 0)}; Nivel 3: {niveles.get('Nivel 3', 0)}. "
                     f"Más altos: {_lista(rs, 5)}. Fuente: {FUENTE}.")
            yield (f"reg-{rs[0]['cve_ent']}-{reg}"[:120], texto,
                   _meta(tipo="region", estado=edo, region=reg, fuente=URL))

    # ---- estado
    for edo, lst in sorted(por_estado.items()):
        vals = [r["tef_adolescente"] for r in lst if r["tef_adolescente"] is not None]
        niveles = Counter(r["nivel_tefa"] for r in lst)
        dist = ", ".join(f"{n}: {niveles[n]}" for n in ORDEN_NIVEL if niveles.get(n))
        nac = sum(r["nacimientos_15_19"] or 0 for r in lst)
        texto = (f"Entidad {edo}: {len(lst)} municipios. TEFA municipal promedio "
                 f"{_f(statistics.mean(vals) if vals else None)}, máxima {_f(max(vals) if vals else None)}, "
                 f"mínima {_f(min(vals) if vals else None)} (nacional {TEFA_NACIONAL}). Distribución por "
                 f"nivel: {dist}. Nacimientos registrados de madres de 15 a 19 años (suma municipal): "
                 f"{nac:,}. Los 10 municipios con TEFA más alta: {_lista(lst, 10)}. Fuente: {FUENTE}.")
        yield f"edo-{lst[0]['cve_ent']}", texto, _meta(tipo="estado", estado=edo, fuente=URL)

    # ---- definiciones (fragmento corto para que "¿qué significa Nivel 4?" lo encuentre)
    yield ("definiciones",
           f"Qué significan los niveles de la TEFA y las claves ND y NE en el archivo de CONAPO. {DEF_NIVELES} "
           "La TEFA es el número de nacimientos de madres de 15 a 19 años por cada mil mujeres de esa edad. "
           "Un asterisco (*) indica que se usó la TEFA de la región. "
           f"Fuente: {FUENTE}.",
           _meta(tipo="nacional", fuente=URL))

    # ---- nacional
    todas = sorted((r for r in filas if r["tef_adolescente"] is not None),
                   key=lambda r: -r["tef_adolescente"])
    niveles = Counter(r["nivel_tefa"] for r in filas)
    texto = (f"Panorama nacional de fecundidad adolescente por municipio, 2023: {len(filas)} municipios. "
             f"Cifra nacional de TEFA: {TEFA_NACIONAL} (ENADID 2023). Distribución: "
             + ", ".join(f"{n}: {niveles[n]}" for n in ORDEN_NIVEL if niveles.get(n))
             + f". {DEF_NIVELES} Los 20 municipios con TEFA más alta del país: "
             + "; ".join(f"{r['municipio']}, {r['estado']} ({r['cve_mun']}) {_f(r['tef_adolescente'])}"
                         for r in todas[:20])
             + f". Fuente: {FUENTE}.")
    yield "nacional", texto, _meta(tipo="nacional", fuente=URL)


def main() -> None:
    if not PUBLICOS.exists():
        sys.exit("❌ No existe datos/publicos.db; corran scripts/preparar_datos_publicos.py")
    con = sqlite3.connect(PUBLICOS)
    con.row_factory = sqlite3.Row
    cols = {r[1] for r in con.execute("PRAGMA table_info(municipios)")}
    if "nivel_tefa" not in cols:
        sys.exit("❌ publicos.db tiene el esquema viejo; vuelvan a correr preparar_datos_publicos.py")
    filas = [dict(r) for r in con.execute("SELECT * FROM municipios")]
    con.close()
    if not filas or any(r["municipio"].startswith("DEMO") for r in filas):
        sys.exit("❌ publicos.db tiene datos DEMO; carguen los reales (sin --demo) antes de dividir.")

    SALIDA.mkdir(parents=True, exist_ok=True)
    salida = SALIDA / "conapo_tefa_fragmentos.jsonl"
    conteo: Counter = Counter()
    with salida.open("w", encoding="utf-8") as f:
        for id_, texto, meta in fragmentos(filas):
            conteo[meta["tipo"]] += 1
            f.write(json.dumps({"id": id_, "texto": texto, "metadatos": meta}, ensure_ascii=False) + "\n")
    for pdf in CRUDOS.rglob("Metodologia_TEFA*.pdf"):
        shutil.copy2(pdf, SALIDA / pdf.name)
        conteo["pdf (metodología)"] += 1
    print(f"✅ {salida.relative_to(RAIZ)}: " + ", ".join(f"{n} {t}" for t, n in conteo.items()))
    print("   Siguiente: python scripts/ingest.py conapo_tefa datos/documentos/conapo_tefa/")


if __name__ == "__main__":
    main()
