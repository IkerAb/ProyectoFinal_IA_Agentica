"""¿Las herramientas usan BIEN los datos? Se cruza cada salida contra la base (SQL directo), sin Gemini.

Evaluador (Meyer): marginación, fecundidad adolescente, estatus de las escuelas (alumnos, internet,
nivel) y cobertura del gobierno. Experto: que lo que recibe del Evaluador llegue sin cambios.
Uso: python -m pytest tests/test_fundamentacion_datos.py -q
"""

import sqlite3

import pytest

from test_herramientas import bases, usar_bases  # noqa: F401  (fixtures compartidas)


def _sql(bases, consulta: str, params: tuple = ()) -> list[dict]:
    con = sqlite3.connect(bases / "publicos.db")
    con.row_factory = sqlite3.Row
    filas = [dict(f) for f in con.execute(consulta, params)]
    con.close()
    return filas


def _niveles():
    from mexico_vivo.tools.datos_publicos import NIVELES_OBJETIVO
    return tuple(NIVELES_OBJETIVO)


def _todos_los_municipios(bases) -> list[str]:
    return [f["cve_mun"] for f in _sql(bases, "SELECT cve_mun FROM municipios ORDER BY cve_mun")]


# ================================================================ marginación y fecundidad
def test_ranking_reporta_marginacion_y_tef_tal_como_estan_en_la_base(bases):
    from mexico_vivo.tools.datos_publicos import municipios_sin_cobertura
    r = municipios_sin_cobertura("", 15, incluir_cubiertos=True)
    assert r["status"] == "ok" and r["municipios"]
    for m in r["municipios"]:
        db = _sql(bases, "SELECT * FROM municipios WHERE cve_mun = ?", (m["cve_mun"],))[0]
        assert (m["grado_marginacion"], m["tef_adolescente"], m["estado"]) == \
               (db["grado_marginacion"], db["tef_adolescente"], db["estado"])
        n_esc = _sql(bases, f"""SELECT COUNT(*) AS n FROM escuelas WHERE cve_mun = ?
                               AND nivel IN ({",".join("?" * len(_niveles()))})""",
                     (m["cve_mun"], *_niveles()))[0]["n"]
        assert m["n_escuelas"] == n_esc
        cubierto = bool(_sql(bases, "SELECT 1 FROM servicios_gobierno WHERE cve_mun = ?", (m["cve_mun"],)))
        assert m["cobertura_gobierno"] is cubierto


def test_puntaje_es_la_formula_declarada():
    """0.5·TEF + 0.3·marginación + 0.2·escuelas − penalización; el modelo no lo puede mover."""
    from mexico_vivo.tools.datos_publicos import PENALIZACION_COBERTURA, PESOS, municipios_sin_cobertura
    for m in municipios_sin_cobertura("", 15, incluir_cubiertos=True)["municipios"]:
        d = m["desglose"]
        esperado = (PESOS["necesidad_tef"] * d["tef"] + PESOS["marginacion"] * d["marginacion"]
                    + PESOS["escuelas"] * d["escuelas"]
                    - (PENALIZACION_COBERTURA if m["cobertura_gobierno"] else 0))
        assert m["puntaje_prioridad"] == pytest.approx(max(esperado, 0), abs=0.01)


def test_mas_marginacion_nunca_baja_el_puntaje_de_marginacion():
    from mexico_vivo.tools.datos_publicos import GRADOS_MARGINACION, municipios_sin_cobertura
    filas = municipios_sin_cobertura("", 15, incluir_cubiertos=True)["municipios"]
    por_grado = sorted((GRADOS_MARGINACION[f["grado_marginacion"].lower()], f["desglose"]["marginacion"])
                       for f in filas if f["grado_marginacion"])
    assert [p for _, p in por_grado] == sorted(p for _, p in por_grado)


def test_marginacion_se_lee_por_grado_no_por_indice_crudo():
    """En el IMM 2020 de CONAPO un índice MÁS alto es MENOS marginación: el puntaje usa el grado."""
    from mexico_vivo.tools.datos_publicos import _puntajes
    base = {"tef_adolescente": 80.0, "n_escuelas": 5, "cobertura_gobierno": False}
    filas = _puntajes([{**base, "cve_mun": "A", "indice_marginacion": 60.0, "grado_marginacion": "Muy alto"},
                       {**base, "cve_mun": "B", "indice_marginacion": 20.0, "grado_marginacion": "Muy bajo"}])
    a, b = sorted(filas, key=lambda f: f["cve_mun"])
    assert a["puntaje_prioridad"] > b["puntaje_prioridad"]


def test_a_igual_marginacion_gana_mas_fecundidad_adolescente():
    from mexico_vivo.tools.datos_publicos import _puntajes
    base = {"grado_marginacion": "Alto", "n_escuelas": 5, "cobertura_gobierno": False}
    a, b = _puntajes([{**base, "cve_mun": "A", "tef_adolescente": 120.0},
                      {**base, "cve_mun": "B", "tef_adolescente": 60.0}])
    assert a["puntaje_prioridad"] > b["puntaje_prioridad"]


def test_cobertura_de_gobierno_coincide_con_la_tabla_en_todos_los_municipios(bases):
    from mexico_vivo.tools.datos_publicos import cobertura_gobierno
    for cve in _todos_los_municipios(bases):
        srv = _sql(bases, "SELECT nombre FROM servicios_gobierno WHERE cve_mun = ?", (cve,))
        r = cobertura_gobierno(cve)
        assert r["tiene_cobertura"] is bool(srv)
        assert sorted(s["nombre"] for s in r["servicios"]) == sorted(s["nombre"] for s in srv)


# ================================================================ estatus de las escuelas
def test_ficha_municipal_suma_alumnos_e_internet_de_la_base(bases):
    from mexico_vivo.tools.datos_publicos import ficha_para_experto
    niv = _niveles()
    for cve in _todos_los_municipios(bases):
        f = ficha_para_experto(cve)
        esc = _sql(bases, f"""SELECT cct, nivel, alumnos, tiene_internet FROM escuelas
                             WHERE cve_mun = ? AND nivel IN ({",".join("?" * len(niv))})""", (cve, *niv))
        assert f["n_escuelas"] == len(esc)
        if f["alumnos_desconocidos"]:
            assert f["escuelas_con_internet"] == -1          # sin 911: desconocido, no "cero"
            continue
        assert f["n_alumnos"] == sum(e["alumnos"] or 0 for e in esc)
        assert f["escuelas_con_internet"] == sum(e["tiene_internet"] or 0 for e in esc)


def test_escuelas_objetivo_son_del_municipio_del_nivel_y_con_su_estatus_real(bases):
    from mexico_vivo.tools.datos_publicos import ficha_para_experto
    for cve in _todos_los_municipios(bases):
        for e in ficha_para_experto(cve)["escuelas_objetivo"]:
            db = _sql(bases, "SELECT * FROM escuelas WHERE cct = ?", (e["cct"],))[0]
            assert db["cve_mun"] == cve
            assert db["nivel"] in _niveles()                  # nunca primaria ni preescolar
            if e["alumnos"] is not None:
                assert (e["alumnos"], e["tiene_internet"]) == (db["alumnos"], db["tiene_internet"])


def test_ficha_de_una_escuela_trae_su_estatus_exacto(bases):
    from mexico_vivo.tools.datos_publicos import ficha_para_experto
    niv = _niveles()
    escuelas = _sql(bases, f"""SELECT * FROM escuelas WHERE nivel IN ({",".join("?" * len(niv))})
                               AND alumnos > 0""", niv)
    assert escuelas
    for e in escuelas:
        f = ficha_para_experto(e["cve_mun"], cct=e["cct"])
        assert (f["n_escuelas"], f["n_alumnos"], f["escuelas_con_internet"]) == \
               (1, e["alumnos"], e["tiene_internet"])


def test_prioridad_de_la_solicitud_sube_con_la_necesidad_del_municipio(bases):
    """Entre escuelas atendibles sin cobertura: más percentil de necesidad → prioridad igual o mayor."""
    from mexico_vivo.tools.datos_publicos import _percentil_necesidad, evaluar_solicitud
    orden = {"baja": 0, "media": 1, "alta": 2}
    niv = _niveles()
    pares = []
    for e in _sql(bases, f"""SELECT e.cct, e.cve_mun FROM escuelas e
                            WHERE e.nivel IN ({",".join("?" * len(niv))})
                            AND e.cve_mun NOT IN (SELECT cve_mun FROM servicios_gobierno)""", niv):
        r = evaluar_solicitud(e["cct"])
        if r["veredicto"] == "ATENDER":
            pares.append((_percentil_necesidad(e["cve_mun"]), orden[r["prioridad"]]))
    assert len({p for _, p in pares}) >= 2, "la base demo debería tener al menos dos prioridades"
    pares.sort()
    assert [p for _, p in pares] == sorted(p for _, p in pares)


# ================================================================ Evaluador → Experto
def test_el_experto_recibe_los_datos_del_evaluador_sin_cambios(bases):
    from mexico_vivo.tools.datos_publicos import ficha_para_experto, municipios_sin_cobertura
    from mexico_vivo.tools.fundacion import disenar_intervencion
    for m in municipios_sin_cobertura("", 5)["municipios"]:
        ficha = ficha_para_experto(m["cve_mun"])
        d = disenar_intervencion(m["cve_mun"])
        if d.get("status") != "ok":
            continue
        assert d["necesidad"]["tef_adolescente"] == ficha["tef_adolescente"]
        assert d["necesidad"]["grado_marginacion"] == ficha["grado_marginacion"]
        plan = d.get("plan_recomendado") or {}
        cct_ficha = {e["cct"] for e in ficha["escuelas_objetivo"]}
        cct_db = {f["cct"] for f in _sql(bases, "SELECT cct FROM escuelas WHERE cve_mun = ?", (m["cve_mun"],))}
        for e in plan.get("escuelas", []):
            assert e["cct"] in cct_db                          # nunca una escuela inventada
            if cct_ficha and len(cct_ficha) == ficha["n_escuelas"]:
                assert e["cct"] in cct_ficha
