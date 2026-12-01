"""Pruebas de las herramientas SIN Gemini (no gastan cuota). Uso: python -m pytest tests/ -q

Construyen bases nuevas en un directorio temporal con los mismos scripts del repo (modo demo),
así que no tocan datos/ ni dependen de que alguien haya corrido los scripts antes.
"""

import importlib.util
import sqlite3
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))


def _script(nombre: str):
    spec = importlib.util.spec_from_file_location(nombre, RAIZ / "scripts" / f"{nombre}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="session")
def bases(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("datos")
    pub = _script("preparar_datos_publicos")
    pub.DESTINO = tmp / "publicos.db"
    con = pub.crear_base()
    pub.cargar_demo(con)
    con.commit()
    con.close()

    fun = _script("generar_datos_sinteticos")
    fun.DESTINO = tmp / "fundacion.db"
    fun.RAIZ = tmp                      # sólo afecta el mensaje final del script
    c = sqlite3.connect(pub.DESTINO)
    filas = c.execute("SELECT cve_mun, municipio, estado FROM municipios").fetchall()
    c.close()
    fun.municipios_disponibles = lambda: filas
    fun.generar(42)
    return tmp


@pytest.fixture(autouse=True)
def usar_bases(bases, monkeypatch, tmp_path):
    import mexico_vivo.db as db
    import mexico_vivo.tools.contacto as contacto
    monkeypatch.setattr(db, "PUBLICOS_DB", bases / "publicos.db")
    monkeypatch.setattr(db, "FUNDACION_DB", bases / "fundacion.db")
    monkeypatch.setattr(contacto, "SALIDA_DIR", tmp_path / "salida")


CUERPO = ("Estimada dirección: la Fundación México Vivo quisiera presentarle el programa Generación "
          "Viva y proponerle una reunión breve para conocer las necesidades de su comunidad escolar.")


# ================================================================ Evaluador
def test_ranking_excluye_cobertura_y_municipios_sin_escuelas():
    from mexico_vivo.tools.datos_publicos import municipios_sin_cobertura
    r = municipios_sin_cobertura("Chiapas", 10)
    assert r["status"] == "ok"
    cves = [m["cve_mun"] for m in r["municipios"]]
    assert "07004" not in cves and "07007" not in cves      # tienen Centro Amigable
    assert "07001" not in cves                               # sin escuelas
    assert cves[0] == "07008"                                # TEF y marginación más altas
    puntajes = [m["puntaje_prioridad"] for m in r["municipios"]]
    assert puntajes == sorted(puntajes, reverse=True)


def test_ranking_puede_incluir_cubiertos():
    from mexico_vivo.tools.datos_publicos import municipios_sin_cobertura
    r = municipios_sin_cobertura("Chiapas", 15, incluir_cubiertos=True)
    cubiertos = {m["cve_mun"]: m for m in r["municipios"] if m["cobertura_gobierno"]}
    assert "07007" in cubiertos
    assert cubiertos["07007"]["desglose"]["penalizacion_cobertura"] > 0


def test_ficha_para_experto_trae_argumentos_de_audit_proposal():
    from mexico_vivo.tools.datos_publicos import ficha_para_experto
    f = ficha_para_experto("20006")
    for k in ("n_escuelas", "n_alumnos", "escuelas_con_internet", "programas_gobierno"):
        assert k in f
    assert "centro_amigable" in f["programas_gobierno"]
    assert ficha_para_experto("99999")["status"] == "error"


def test_comparar_municipios():
    from mexico_vivo.tools.datos_publicos import comparar_municipios
    r = comparar_municipios("07008, 07006, 99999")
    assert r["no_encontrados"] == ["99999"]
    assert [m["cve_mun"] for m in r["comparacion"]] == ["07008", "07006"]
    assert comparar_municipios("07008")["status"] == "error"


def test_detectar_estado():
    from mexico_vivo.tools.rag import detectar_estado, estado_canonico
    assert detectar_estado("DIRECTORIO BAJA CALIFORNIA SUR La Paz") == "Baja California Sur"
    assert detectar_estado("Servicios en Tuxtla, Chiapas") == "Chiapas"
    assert estado_canonico("cdmx") == "Ciudad de México"
    assert estado_canonico("narnia") == ""


# ================================================================ Contactador
def test_planear_proceso_ordena_escuela_luego_municipio():
    from mexico_vivo.tools.contacto import planear_proceso_contacto
    r = planear_proceso_contacto("07008", "generacion_viva", "DEMO070081,NOEXISTE")
    tipos = [p["tipo"] for p in r["pasos"]]
    assert tipos[0] == "escuela" and "gobierno_municipal" in tipos
    assert any("NOEXISTE" in o["nombre"] for o in r["omitidos"])
    assert planear_proceso_contacto("07008", "P01")["status"] == "error"


def test_enviar_correo_bloquea_correo_inventado_tipo_y_programa():
    from mexico_vivo.tools.contacto import enviar_correo
    assert enviar_correo("director.real@gmail.com", "escuela", "07008", "Hola", CUERPO,
                         "generacion_viva")["status"] == "error"
    assert enviar_correo("presidencia07008@demo.example", "escuela", "07008", "Hola", CUERPO,
                         "generacion_viva")["status"] == "error"
    assert enviar_correo("escuela070081@demo.example", "escuela", "07008", "Hola", CUERPO,
                         "P01")["status"] == "error"
    assert enviar_correo("escuela070081@demo.example", "escuela", "07008", "Hola", "corto",
                         "generacion_viva")["status"] == "error"


def test_proceso_completo_envio_duplicado_y_seguimiento():
    from mexico_vivo.tools.contacto import (contactos_pendientes, enviar_correo, estado_proceso,
                                            registrar_seguimiento)
    r1 = enviar_correo("escuela200020@demo.example", "escuela", "20002", "Propuesta", CUERPO,
                       "generacion_viva")
    assert r1["status"] == "ok", r1
    # mismo destinatario (otra capitalización) → bloqueado
    assert enviar_correo("ESCUELA200020@demo.example", "escuela", "20002", "Otra", CUERPO,
                         "generacion_viva")["status"] == "error"
    r2 = enviar_correo("presidencia20002@demo.example", "gobierno_municipal", "20002", "Propuesta",
                       CUERPO, "generacion_viva")
    assert r2["proceso_id"] == r1["proceso_id"]               # mismo proceso (municipio, programa)

    assert registrar_seguimiento(r1["contacto_id"], "respondio", "Quieren reunión")["etapa_proceso"] == "en_conversacion"
    # un "sin respuesta" de otra institución no hace retroceder el proceso
    assert registrar_seguimiento(r2["contacto_id"], "sin_respuesta", "")["etapa_proceso"] == "en_conversacion"
    assert registrar_seguimiento(999, "respondio", "")["status"] == "error"

    proc = estado_proceso("20002")["procesos"][0]
    assert proc["etapa"] == "en_conversacion" and len(proc["contactos"]) == 2
    assert any(p["contacto_id"] == r2["contacto_id"] for p in contactos_pendientes(0)["pendientes"])


def test_rechazo_cierra_proceso_solo_si_nadie_sigue_activo():
    from mexico_vivo.tools.contacto import enviar_correo, registrar_seguimiento
    a = enviar_correo("escuela200050@demo.example", "escuela", "20005", "Propuesta", CUERPO, "paress")
    b = enviar_correo("presidencia20005@demo.example", "gobierno_municipal", "20005", "Propuesta",
                      CUERPO, "paress")
    assert registrar_seguimiento(a["contacto_id"], "rechazo", "")["etapa_proceso"] == "en_seguimiento"
    assert registrar_seguimiento(b["contacto_id"], "rechazo", "")["etapa_proceso"] == "rechazado"


# ================================================================ Experto (contrato con el Evaluador)
def test_ficha_alimenta_audit_proposal():
    from mexico_vivo.tools.datos_publicos import ficha_para_experto
    from mexico_vivo.tools.fundacion import audit_proposal
    f = ficha_para_experto("07008")
    r = audit_proposal(f["cve_mun"], f["municipio"], f["estado"], "generacion_viva", f["n_escuelas"],
                       f["n_alumnos"], f["escuelas_con_internet"], f["programas_gobierno"])
    assert r["status"] == "ok"
    assert r["veredicto_preliminar"] in {"APROBABLE", "NO_VIABLE", "DUPLICADO", "REQUIERE_INFORMACION"}


# ================================================================ Orquestación
def test_arbol_de_agentes():
    from mexico_vivo.agent import crear_intervencion, root_agent
    assert root_agent.name == "coordinador"
    assert {a.name for a in root_agent.sub_agents} == {
        "intervencion", "consulta_datos", "consulta_fundacion", "seguimiento"}
    pipeline = crear_intervencion()
    loop, contactador = pipeline.sub_agents
    assert [a.name for a in loop.sub_agents] == ["evaluador", "experto_fundacion"]
    assert contactador.name == "contactador"


# ================================================================ Datos reales CONAPO + división RAG
ARCHIVO_TEFA = RAIZ / "datos" / "crudos" / "conapo_tefa" / "Fecundidad_TEFA_NAC_2023_EV.xlsx"


@pytest.mark.skipif(not ARCHIVO_TEFA.exists(), reason="archivo real de CONAPO no descargado")
def test_carga_real_conapo_tefa_2023(tmp_path):
    pub = _script("preparar_datos_publicos")
    pub.CRUDOS = ARCHIVO_TEFA.parent
    con = sqlite3.connect(":memory:")
    con.executescript(pub.ESQUEMA)
    pub.cargar_reales(con)
    n, con_tefa, estados = con.execute(
        "SELECT COUNT(*), COUNT(tef_adolescente), COUNT(DISTINCT estado) FROM municipios").fetchone()
    assert (n, con_tefa, estados) == (2475, 2468, 32)
    fila = con.execute("SELECT municipio, estado, nivel_tefa, region FROM municipios WHERE cve_mun = '07035'").fetchone()
    assert fila == ("Frontera Hidalgo", "Chiapas", "Nivel 4", "Soconusco")
    # nombres de entidad uniformes con el resto del sistema
    assert con.execute("SELECT COUNT(*) FROM municipios WHERE estado = 'Coahuila'").fetchone()[0] == 38


def _filas_falsas():
    base = dict(cve_ent="12", estado="Guerrero", poblacion_15_19=1000, indice_marginacion=None,
                grado_marginacion=None)
    return [
        {**base, "cve_mun": "12001", "municipio": "Alfa", "tef_adolescente": 120.0, "nivel_tefa": "Nivel 4",
         "region": "La Montaña", "nacimientos_15_19": 120},
        {**base, "cve_mun": "12002", "municipio": "Beta", "tef_adolescente": 40.0,
         "nivel_tefa": "Debajo del valor nacional", "region": "La Montaña", "nacimientos_15_19": None},
        {**base, "cve_mun": "12003", "municipio": "Gama", "tef_adolescente": None, "nivel_tefa": "ND",
         "region": "Costa Chica", "nacimientos_15_19": None},
    ]


def test_division_rag_granularidades_y_metadatos():
    div = _script("dividir_dataset_rag")
    frags = list(div.fragmentos(_filas_falsas()))
    tipos = [m["tipo"] for _, _, m in frags]
    assert tipos.count("municipio") == 3 and tipos.count("region") == 2
    assert tipos.count("estado") == 1 and tipos.count("nacional") == 2
    assert len({i for i, _, _ in frags}) == len(frags)                 # ids únicos
    for _, texto, meta in frags:
        assert all(v is not None for v in meta.values())              # Chroma no acepta None
        assert "CONAPO" in texto
    alfa = next(t for i, t, _ in frags if i == "mun-12001")
    assert "lugar 1 de 2" in alfa and "Nivel 4" in alfa
    gama = next(t for i, t, _ in frags if i == "mun-12003")
    assert "nueva creación" in gama


def test_ingest_lee_jsonl_generico(tmp_path):
    import json
    ing = _script("ingest")
    ruta = tmp_path / "f.jsonl"
    ruta.write_text(json.dumps({"id": "x1", "texto": "hola", "metadatos": {"tipo": "estado"}}) + "\n")
    assert list(ing.desde_jsonl(ruta)) == [("x1", "hola", {"archivo": "f.jsonl", "tipo": "estado"})]


# ================================================================ Candados del estado (bug encontrado en adk web)
class _Ctx:
    """Imita el ToolContext de ADK: state + actions."""
    def __init__(self, state=None):
        self.state = dict(state or {})
        self.actions = type("A", (), {"escalate": False, "skip_summarization": False})()


AUDITORIA = ("### Auditoría de intervención\n**Municipio:** DEMO Chiapas 8 (07008), Chiapas\n"
             "**Programa considerado:** Generación Viva (generacion_viva)\n" + "Detalle de recursos. " * 12)


def test_registrar_decision_escribe_estado_y_cierra_ciclo():
    from mexico_vivo.tools.fundacion import registrar_decision
    ctx = _Ctx()
    assert registrar_decision("APROBADO", AUDITORIA, ctx)["cierra_ciclo"] is True
    assert ctx.state["revision_experto"].startswith("DECISIÓN: APROBADO")
    assert ctx.actions.escalate and ctx.actions.skip_summarization
    ctx2 = _Ctx()
    registrar_decision("rechazado", AUDITORIA, ctx2)
    assert ctx2.state["revision_experto"].startswith("DECISIÓN: RECHAZADO") and not ctx2.actions.escalate
    assert registrar_decision("requiere informacion", AUDITORIA, _Ctx())["decision"] == "REQUIERE INFORMACIÓN"
    assert registrar_decision("APROBADO", "muy corta", _Ctx())["status"] == "error"
    assert registrar_decision("QUIZÁ", AUDITORIA, _Ctx())["status"] == "error"


def test_enviar_correo_exige_plan_aprobado_del_mismo_municipio_y_programa():
    from mexico_vivo.tools.contacto import enviar_correo
    args = ("escuela070081@demo.example", "escuela", "07008", "Propuesta", CUERPO, "generacion_viva")
    assert "No hay plan" in enviar_correo(*args, tool_context=_Ctx())["mensaje"]
    rechazado = _Ctx({"revision_experto": "DECISIÓN: RECHAZADO\n\n" + AUDITORIA})
    assert "no está aprobado" in enviar_correo(*args, tool_context=rechazado)["mensaje"]
    otro = _Ctx({"revision_experto": "DECISIÓN: APROBADO\n\n" + AUDITORIA})
    assert "no corresponde" in enviar_correo("escuela070081@demo.example", "escuela", "07008", "Propuesta",
                                             CUERPO, "paress", tool_context=otro)["mensaje"]
    assert enviar_correo(*args, tool_context=otro)["status"] == "ok"


def test_prevalidar_envio_bloquea_antes_de_pedir_aprobacion():
    from mexico_vivo.tools.contacto import prevalidar_envio
    tool = type("T", (), {"name": "enviar_correo"})()
    plan = _Ctx({"revision_experto": "DECISIÓN: APROBADO\n\n" + AUDITORIA})
    args = dict(destinatario="escuela070080@demo.example", tipo_destinatario="escuela", cve_mun="07008",
                asunto="Propuesta", cuerpo=CUERPO, programa_id="generacion_viva")
    assert prevalidar_envio(tool, args, plan) is None                      # válido → ADK pide aprobación
    con_cifras = {**args, "cuerpo": CUERPO + " El costo será de $81,660 MXN."}
    r = prevalidar_envio(tool, con_cifras, plan)
    assert r["status"] == "error" and "No se pidió aprobación" in r["nota"]
    assert prevalidar_envio(tool, {**args, "destinatario": "hacker@evil.example"}, plan)["status"] == "error"
    assert prevalidar_envio(tool, args, _Ctx())["status"] == "error"         # sin plan
    otra = type("T", (), {"name": "historial_contactos"})()
    assert prevalidar_envio(otra, {}, _Ctx()) is None                       # sólo afecta a enviar_correo
