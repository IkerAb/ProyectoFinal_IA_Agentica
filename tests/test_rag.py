"""¿El RAG recupera lo correcto? Corre contra el chroma_db LOCAL (no se sube al repo) sin Gemini.

Si una colección no está indexada, su prueba se SALTA con el motivo (python -m pytest -rs):
indexar con scripts/ingest.py. Las consultas y lo esperado se fijaron el 2026-12-03 con
multilingual-e5-small; no se cambian para que pasen.
Uso: python -m pytest tests/test_rag.py -q -rs
"""

import pytest

pytest.importorskip("chromadb")
pytest.importorskip("sentence_transformers")


def _coleccion_o_saltar(nombre: str) -> None:
    from mexico_vivo.tools.rag import _cliente
    try:
        _cliente().get_collection(nombre)
    except Exception:
        pytest.skip(f"colección {nombre!r} no indexada en chroma_db/ (correr scripts/ingest.py {nombre})")


# ================================================================ Experto: catálogo de programas
# necesidad en lenguaje natural → programa que la atiende según su descripción oficial
CONSULTAS_PROGRAMAS = [
    ("educación sexual en secundarias con participación de docentes", "generacion_viva", 1),
    ("formar jóvenes como agentes de cambio en salud sexual en su comunidad", "paress", 1),
    ("capacitaciones para entornos laborales incluyentes", "empresa_viva", 1),
    ("atención médica y psicológica en un centro comunitario", "assi_vivo", 1),
    ("contenidos digitales para conversar sobre sexo y relaciones", "hablemos_de_sexo_y_amor", 1),
    ("plataforma en línea con información sobre sexualidad para la juventud", "incidencias", 1),
    ("prevención del embarazo adolescente en escuelas", "generacion_viva", 2),
]


@pytest.mark.parametrize("necesidad,esperado,top", CONSULTAS_PROGRAMAS)
def test_search_programs_recupera_el_programa_que_atiende_la_necesidad(necesidad, esperado, top):
    _coleccion_o_saltar("programas")
    from mexico_vivo.tools.fundacion import search_programs
    r = search_programs(necesidad, 3)
    assert r["modo"] == "rag_embeddings", "cayó al respaldo léxico: el RAG no se usó"
    assert esperado in [p["program_id"] for p in r["programas"][:top]]


def test_search_programs_cita_la_fuente_oficial_del_catalogo():
    _coleccion_o_saltar("programas")
    from mexico_vivo.tools.fundacion import _catalogo, search_programs
    for p in search_programs("salud sexual para jóvenes", 6)["programas"]:
        assert p["program_id"] in _catalogo()                 # nada fuera del catálogo verificado
        assert p["fuente"] == _catalogo()[p["program_id"]]["sources"][0]["url"]
        assert p["fuente"].startswith("http")


def test_coleccion_programas_tiene_todo_el_catalogo():
    _coleccion_o_saltar("programas")
    from mexico_vivo.tools.fundacion import _catalogo
    from mexico_vivo.tools.rag import _cliente
    meta = _cliente().get_collection("programas").get(include=["metadatas"])["metadatas"]
    assert {m["program_id"] for m in meta} == set(_catalogo())


# ================================================================ Evaluador: CONAPO TEFA
def test_buscar_fecundidad_respeta_el_filtro_de_estado():
    _coleccion_o_saltar("conapo_tefa")
    from mexico_vivo.tools.rag import buscar_fecundidad
    r = buscar_fecundidad("fecundidad adolescente en la Montaña de Guerrero", estado="guerrero", k=5)
    assert r["status"] == "ok"
    assert {x["estado"] for x in r["resultados"]} == {"Guerrero"}


def test_buscar_fecundidad_respeta_la_granularidad():
    _coleccion_o_saltar("conapo_tefa")
    from mexico_vivo.tools.rag import buscar_fecundidad
    r = buscar_fecundidad("tasa de fecundidad adolescente del país", tipo="nacional", k=3)
    assert r["status"] == "ok" and {x["tipo"] for x in r["resultados"]} == {"nacional"}
    assert buscar_fecundidad("x", tipo="colonia")["status"] == "error"
    assert buscar_fecundidad("x", estado="Atlántida")["status"] == "error"


def test_metodologia_conapo_se_recupera_con_pagina_para_citar():
    _coleccion_o_saltar("conapo_tefa")
    from mexico_vivo.tools.rag import buscar_fecundidad
    r = buscar_fecundidad("cómo se calcula la tasa específica de fecundidad adolescente, metodología", k=3)
    pdf = [x for x in r["resultados"] if x["archivo"].lower().endswith(".pdf")]
    assert pdf, "la metodología oficial no aparece entre los resultados"
    assert all("pagina" in x for x in pdf)


# ================================================================ Evaluador: Centros Amigables
def test_directorio_de_centros_amigables_se_recupera_por_estado():
    _coleccion_o_saltar("centros_amigables")
    from mexico_vivo.tools.rag import buscar_centros_amigables
    r = buscar_centros_amigables("centro amigable para adolescentes", estado="Chiapas", k=3)
    assert r["status"] == "ok"
    assert all("pagina" in x and "archivo" in x for x in r["resultados"])
