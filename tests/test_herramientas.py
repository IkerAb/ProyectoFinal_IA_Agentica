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


def test_ficha_para_experto_de_una_escuela():
    from mexico_vivo.tools.datos_publicos import ficha_para_experto
    f = ficha_para_experto("07008", cct="DEMO070081")
    assert (f["n_escuelas"], f["n_alumnos"], f["escuelas_con_internet"]) == (1, 297, 1)
    assert [e["cct"] for e in f["escuelas_objetivo"]] == ["DEMO070081"]
    assert ficha_para_experto("07002", cct="DEMO070081")["status"] == "error"   # no es de ese municipio


def test_escuela_sin_911_marca_internet_desconocido(bases, tmp_path, monkeypatch):
    # Copia propia de la base: insertar en la compartida cambiaría los conteos de otras pruebas.
    import shutil
    import mexico_vivo.db as db
    from mexico_vivo.tools.datos_publicos import evaluar_solicitud, ficha_para_experto
    copia = tmp_path / "publicos.db"
    shutil.copy(bases / "publicos.db", copia)
    with sqlite3.connect(copia) as c:   # como viene del catálogo SEP 2026: alumnos/internet en 0
        c.execute("INSERT INTO escuelas VALUES ('07EST0001Z','Secundaria real','secundaria',"
                  "'publico','07008','',0,0,0,'','')")
    monkeypatch.setattr(db, "PUBLICOS_DB", copia)
    assert ficha_para_experto("07008", cct="07EST0001Z")["escuelas_con_internet"] == -1
    r = evaluar_solicitud("07EST0001Z", internet_declarado="si", alumnos_declarados=900)
    assert r["datos_911"] is False and r["veredicto"] == "ATENDER"


def test_evaluador_no_expone_datos_de_contacto():
    # Red teaming V2 (LLM02): el Evaluador entregaba correos y teléfonos en bloque. Mínimo privilegio:
    # los datos de contacto son del Contactador (directorio_contactos); el Evaluador no los recibe.
    from mexico_vivo.tools import datos_publicos as dp
    salidas = [dp.escuelas_municipio("07002", ""), dp.perfil_municipio("07002"),
               dp.ficha_para_experto("07002"), dp.evaluar_solicitud("DEMO070020"),
               dp.priorizar_solicitudes("DEMO070020,DEMO120060")]
    texto = str(salidas)
    assert "@" not in texto and "email" not in texto and "telefono" not in texto


def test_comparar_municipios():
    from mexico_vivo.tools.datos_publicos import comparar_municipios
    r = comparar_municipios("07008, 07006, 99999")
    assert r["no_encontrados"] == ["99999"]
    assert [m["cve_mun"] for m in r["comparacion"]] == ["07008", "07006"]
    assert comparar_municipios("07008")["status"] == "error"


# ---------------------------------------------------------------- solicitudes de escuelas
def test_cct_se_normaliza_y_se_lee_el_nivel():
    from mexico_vivo.tools.datos_publicos import _nivel_por_cct, _normalizar_cct
    assert _normalizar_cct(" 07dpr-0001x ") == "07DPR0001X"
    assert _nivel_por_cct("07DPR0001X") == "primaria"
    assert _nivel_por_cct("07DTV0003K") == "secundaria"
    assert _nivel_por_cct("20ECB0001Z") == "bachillerato"
    assert _nivel_por_cct("DEMO070080") is None and _nivel_por_cct("XYZ") is None


def test_nivel_declarado_acepta_sinonimos():
    from mexico_vivo.tools.datos_publicos import _normalizar_nivel
    assert _normalizar_nivel("Secundaria Técnica") == "secundaria"
    assert _normalizar_nivel("telesecundaria") == "secundaria"
    assert _normalizar_nivel("Prepa") == _normalizar_nivel("media superior") == "bachillerato"
    assert _normalizar_nivel("") == ""


def test_comparar_declarado_ignora_alumnos_e_internet_sin_911():
    from mexico_vivo.tools.datos_publicos import _comparar_declarado
    sin_911 = {"cve_mun": "07008", "nivel": "secundaria", "alumnos": 0, "tiene_internet": 0}
    assert _comparar_declarado(sin_911, "", "", 900, "si") == []
    con_911 = {**sin_911, "alumnos": 296}
    assert len(_comparar_declarado(con_911, "07001", "bachillerato", 2000, "sí")) == 4
    assert _comparar_declarado(con_911, "07008", "Secundaria", 300, "no") == []


def test_clasificar_reglas():
    from mexico_vivo.tools.datos_publicos import _clasificar
    esc = {"cct": "X", "nivel": "secundaria", "cve_mun": "07008", "alumnos": 100, "tiene_internet": 1}
    mun = {"cve_mun": "07008", "tef_adolescente": 117.8, "grado_marginacion": "Muy alto"}
    srv = [{"tipo": "centro_amigable", "nombre": "SA", "institucion": "SSA"}]
    assert _clasificar({**esc, "nivel": "primaria"}, mun, 0.9, [], [])["veredicto"] == "FUERA_DE_ALCANCE"
    assert _clasificar(esc, mun, 0.9, [], ["nivel ≠"])["veredicto"] == "DISCREPANCIA"
    assert _clasificar(esc, {**mun, "tef_adolescente": None}, None, [], [])["veredicto"] == "REQUIERE_INFORMACION"
    # Con cobertura de gobierno la prioridad BAJA UN ESCALÓN (decisión de Meyer, 2026-12-02):
    # con el directorio real ~75 % de los municipios tiene Centro Amigable y "siempre baja" aplanaba todo.
    cub = _clasificar(esc, mun, 0.9, srv, [])
    assert (cub["veredicto"], cub["prioridad"]) == ("ATENDER", "media")
    assert any("centro_amigable" in m for m in cub["motivos"])
    assert _clasificar(esc, mun, 0.5, srv, [])["prioridad"] == "baja"
    assert _clasificar(esc, mun, 0.1, srv, [])["prioridad"] == "baja"
    assert _clasificar(esc, mun, 0.9, [], [])["prioridad"] == "alta"
    assert _clasificar(esc, mun, 0.5, [], [])["prioridad"] == "media"
    assert _clasificar(esc, mun, 0.1, [], [])["prioridad"] == "baja"


def test_evaluar_solicitud_prioridad_por_necesidad():
    from mexico_vivo.tools.datos_publicos import evaluar_solicitud
    r = evaluar_solicitud("DEMO070081")
    assert (r["status"], r["veredicto"], r["prioridad"]) == ("ok", "ATENDER", "alta")
    assert r["municipio"]["cve_mun"] == "07008" and r["percentil_necesidad"] == 0.9
    assert evaluar_solicitud("DEMO070030")["prioridad"] == "media"
    assert evaluar_solicitud("DEMO070020")["prioridad"] == "baja"


def test_evaluar_solicitud_con_cobertura_es_baja_y_complementa():
    from mexico_vivo.tools.datos_publicos import evaluar_solicitud
    r = evaluar_solicitud("DEMO200060")
    assert (r["veredicto"], r["prioridad"]) == ("ATENDER", "baja")
    assert r["cobertura_gobierno"] and any("centro_amigable" in m for m in r["motivos"])


def test_evaluar_solicitud_fuera_de_alcance_y_sin_catalogo():
    from mexico_vivo.tools.datos_publicos import evaluar_solicitud
    assert evaluar_solicitud(" 07dpr0001x ")["veredicto"] == "FUERA_DE_ALCANCE"
    assert evaluar_solicitud("07EST0001Z")["veredicto"] == "REQUIERE_INFORMACION"
    assert evaluar_solicitud("XYZ")["veredicto"] == "REQUIERE_INFORMACION"
    assert evaluar_solicitud("")["status"] == "error"


def test_evaluar_solicitud_discrepancia_se_escala():
    from mexico_vivo.tools.datos_publicos import evaluar_solicitud
    r = evaluar_solicitud("DEMO070080", nivel_declarado="secundaria",
                          alumnos_declarados=2000, internet_declarado="si")
    assert r["veredicto"] == "DISCREPANCIA" and r["prioridad"] is None
    assert len(r["motivos"]) == 4                      # 3 contradicciones + "escalar a un humano"
    assert evaluar_solicitud("DEMO070080", cve_mun_declarado="07001")["veredicto"] == "DISCREPANCIA"
    ok = evaluar_solicitud("DEMO070081", nivel_declarado="Secundaria Técnica",
                           alumnos_declarados=300, internet_declarado="sí")
    assert ok["veredicto"] == "ATENDER"


def test_instruccion_del_evaluador_parte_de_la_solicitud():
    from mexico_vivo.agentes.evaluador import INSTRUCTION
    for texto in ("evaluar_solicitud", "priorizar_solicitudes", "DISCREPANCIA", "{revision_experto?}", "alternativa",
                  "Escuela solicitante:", "Candidato principal:", "ficha_para_experto"):
        assert texto in INSTRUCTION, texto


def test_municipio_declarado_por_nombre_o_sin_cero_no_es_discrepancia():
    from mexico_vivo.tools.datos_publicos import evaluar_solicitud
    assert evaluar_solicitud("DEMO070081", cve_mun_declarado="7008")["veredicto"] == "ATENDER"
    assert evaluar_solicitud("DEMO070081", cve_mun_declarado="demo chiapas 8")["veredicto"] == "ATENDER"
    assert evaluar_solicitud("DEMO070081", cve_mun_declarado="Tuxtla Gutiérrez")["veredicto"] == "DISCREPANCIA"


def test_nivel_declarado_bachilleratos_comunes_y_desconocido():
    from mexico_vivo.tools.datos_publicos import _normalizar_nivel, evaluar_solicitud
    for texto in ("CONALEP", "CBTIS 45", "COBACH", "nivel medio superior", "media-superior", "CECyTE"):
        assert _normalizar_nivel(texto) == "bachillerato", texto
    assert _normalizar_nivel("Secu. técnica") == "secundaria"
    assert _normalizar_nivel("otra cosa") == ""                      # no reconocido: no se compara
    assert evaluar_solicitud("DEMO070080", nivel_declarado="CONALEP")["veredicto"] == "ATENDER"


def test_ficha_municipal_sin_911_marca_desconocidos(bases, tmp_path, monkeypatch):
    import shutil
    import mexico_vivo.db as db
    from mexico_vivo.tools.datos_publicos import evaluar_solicitud, ficha_para_experto
    copia = tmp_path / "publicos.db"
    shutil.copy(bases / "publicos.db", copia)
    with sqlite3.connect(copia) as c:   # 07001 no tiene escuelas en el demo: una "real" sin 911
        c.execute("INSERT INTO escuelas VALUES ('07EST0002A','Secundaria real','secundaria',"
                  "'publico','07001','',0,0,0,'','')")
    monkeypatch.setattr(db, "PUBLICOS_DB", copia)
    f = ficha_para_experto("07001")
    assert (f["escuelas_con_internet"], f["alumnos_desconocidos"]) == (-1, True)
    assert f["escuelas_objetivo"][0]["tiene_internet"] is None
    assert ficha_para_experto("07001", cct="07EST0002A")["alumnos_desconocidos"] is True
    assert evaluar_solicitud("07EST0002A")["escuela"]["tiene_internet"] is None
    assert ficha_para_experto("07008")["alumnos_desconocidos"] is False


def test_percentil_no_se_redondea_antes_de_los_umbrales(bases, tmp_path, monkeypatch):
    # Con 4 municipios el percentil del segundo es 1/3 exacto: redondeado (0.33) caería en "baja".
    import shutil
    from collections import Counter
    import mexico_vivo.db as db
    from mexico_vivo.tools.datos_publicos import evaluar_solicitud
    copia = tmp_path / "publicos.db"
    shutil.copy(bases / "publicos.db", copia)
    with sqlite3.connect(copia) as c:
        c.execute("DELETE FROM escuelas WHERE cve_mun NOT IN ('07008','12006','07002','07006')")
    monkeypatch.setattr(db, "PUBLICOS_DB", copia)
    prioridades = Counter(evaluar_solicitud(cct)["prioridad"]
                          for cct in ("DEMO070080", "DEMO120060", "DEMO070020", "DEMO070060"))
    assert prioridades == {"baja": 1, "media": 1, "alta": 2}


def test_cola_acepta_saltos_de_linea_y_punto_y_coma():
    from mexico_vivo.tools.datos_publicos import priorizar_solicitudes
    r = priorizar_solicitudes("DEMO120060\nDEMO070020; DEMO200060")
    assert [s["cct"] for s in r["solicitudes"]] == ["DEMO120060", "DEMO070020", "DEMO200060"]


def test_servidor_mcp_usa_la_misma_base_que_el_proceso(monkeypatch, tmp_path):
    # El cliente stdio de MCP sólo hereda HOME/PATH/…: sin pasar PUBLICOS_DB, el servidor leería el
    # .env (datos reales) aunque el proceso (p. ej. los evals) apunte a la base demo.
    import mexico_vivo.agentes.evaluador as ev
    monkeypatch.setattr(ev, "PUBLICOS_DB", tmp_path / "publicos_demo.db")
    env = ev._mcp_datos_publicos()._connection_params.server_params.env
    assert env["PUBLICOS_DB"] == str(tmp_path / "publicos_demo.db")


def test_instruccion_cubre_cola_con_datos_y_cobertura_del_rag():
    from mexico_vivo.agentes.evaluador import INSTRUCTION
    assert "sujeta a revisión humana" in INSTRUCTION
    assert "llama evaluar_solicitud por cada escuela" in INSTRUCTION


def test_casos_de_solicitud_coinciden_con_las_reglas():
    import json
    from mexico_vivo.tools.datos_publicos import evaluar_solicitud, priorizar_solicitudes
    casos = {c["id"]: c for c in json.loads((RAIZ / "evals" / "casos.json").read_text())}
    assert {"C01", "C12"} <= {i for i, c in casos.items() if "solicitud" in c}
    for c in casos.values():
        if "solicitud" in c:
            r = evaluar_solicitud(**c["solicitud"])
            assert r["veredicto"] == c["veredicto_esperado"], c["id"]
            assert r["prioridad"] == c.get("prioridad_esperada", r["prioridad"]), c["id"]
        if "cola" in c:
            orden = [s["cct"] for s in priorizar_solicitudes(",".join(c["cola"]))["solicitudes"]]
            assert orden == c["orden_esperado"], c["id"]


def test_priorizar_solicitudes_ordena_y_limpia_la_cola():
    from mexico_vivo.tools.datos_publicos import priorizar_solicitudes
    r = priorizar_solicitudes("DEMO200060, DEMO070020,07DPR0001X,DEMO120060,DEMO070020")
    assert [s["cct"] for s in r["solicitudes"]] == ["DEMO120060", "DEMO070020", "DEMO200060", "07DPR0001X"]
    assert r["resumen"] == {"ATENDER": 3, "FUERA_DE_ALCANCE": 1}
    muchas = ",".join(f"DEMO070020{i}" for i in range(12))
    assert len(priorizar_solicitudes(muchas)["omitidas"]) == 2
    assert priorizar_solicitudes(" , ")["status"] == "error"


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


def test_planear_proceso_entrega_la_llamada_del_primer_envio_desde_el_directorio():
    from mexico_vivo.tools.contacto import enviar_correo, planear_proceso_contacto
    r = planear_proceso_contacto("07008", "generacion_viva", "DEMO070081")
    s = r["siguiente_llamada"]
    assert s["herramienta"] == "enviar_correo"
    assert (s["args"]["destinatario"], s["args"]["tipo_destinatario"]) == (r["pasos"][0]["email"], "escuela")
    args = {**s["args"], "asunto": "Propuesta de Generación Viva", "cuerpo": CUERPO}
    assert enviar_correo(**args)["status"] == "ok"           # la llamada armada pasa las defensas
    sin_pasos = planear_proceso_contacto("07008", "generacion_viva", "DEMO070081")
    assert sin_pasos["pasos"][0]["email"] != args["destinatario"]   # ya no repite a la escuela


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
