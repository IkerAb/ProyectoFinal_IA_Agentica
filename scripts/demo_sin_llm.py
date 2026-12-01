"""Demo del flujo completo SIN Gemini: llama las mismas herramientas que usan los agentes, en el
orden en que las usaría cada uno, y muestra qué se pasan entre sí.

Sirve para presentar el sistema sin gastar cuota y para ver que los datos y las herramientas
funcionan antes de probar los agentes en `adk web`.

  Evaluador  → municipios_sin_cobertura, buscar_fecundidad (RAG), ficha_para_experto
  Experto    → search_programs (RAG), audit_proposal, calculate_intervention_cost
  Contactador→ planear_proceso_contacto, enviar_correo (SIMULADO), registrar_seguimiento

Trabaja sobre COPIAS temporales de las bases: no modifica datos/.

Uso:
  python scripts/demo_sin_llm.py                    # datos demo
  python scripts/demo_sin_llm.py --real Guerrero    # TEFA real de CONAPO + escuelas DEMO
"""

import argparse
import contextlib
import importlib.util
import io
import json
import logging
import os
import sys
import tempfile
import textwrap
import warnings
from datetime import date
from pathlib import Path

# ---- consola limpia para presentar (antes de importar torch / sentence-transformers)
os.environ.setdefault("HF_HUB_OFFLINE", "1")                 # el modelo e5 ya está en caché
os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
os.environ.setdefault("FECHA_HOY", date.today().isoformat())  # seguimientos con la fecha real
warnings.filterwarnings("ignore")
for nombre in ("torch", "torch.distributed.elastic", "sentence_transformers", "transformers",
               "huggingface_hub", "chromadb"):
    logging.getLogger(nombre).setLevel(logging.ERROR)

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))


def _script(nombre: str):
    spec = importlib.util.spec_from_file_location(nombre, RAIZ / "scripts" / f"{nombre}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def titulo(t: str) -> None:
    print(f"\n{'═' * 78}\n {t}\n{'═' * 78}")


def paso(agente: str, herramienta: str) -> None:
    print(f"\n▶ [{agente}] {herramienta}")


def muestra(obj, max_chars: int = 900) -> None:
    txt = json.dumps(obj, ensure_ascii=False, indent=2)
    print(textwrap.indent(txt if len(txt) <= max_chars else txt[:max_chars] + "\n…", "   "))


def preparar_bases(tmp: Path, real: bool) -> None:
    with contextlib.redirect_stdout(io.StringIO()):   # los mensajes de carga no aportan a la demo
        _preparar_bases(tmp, real)


def _preparar_bases(tmp: Path, real: bool) -> None:
    import mexico_vivo.db as db
    import mexico_vivo.tools.contacto as contacto

    pub = _script("preparar_datos_publicos")
    pub.DESTINO = tmp / "publicos.db"
    con = pub.crear_base()
    if real:
        pub.cargar_reales(con)
        pub.escuelas_demo_para_reales(con)
    else:
        pub.cargar_demo(con)
    con.commit()
    filas = con.execute("SELECT cve_mun, municipio, estado FROM municipios").fetchall()
    con.close()

    fun = _script("generar_datos_sinteticos")
    fun.DESTINO, fun.RAIZ = tmp / "fundacion.db", tmp
    fun.municipios_disponibles = lambda: filas
    fun.generar(42)

    db.PUBLICOS_DB, db.FUNDACION_DB = pub.DESTINO, fun.DESTINO
    contacto.SALIDA_DIR = tmp / "salida"


def main(estado: str, real: bool) -> None:
    tmp = Path(tempfile.mkdtemp(prefix="demo_mexico_vivo_"))
    preparar_bases(tmp, real)
    from mexico_vivo.config import FECHA_HOY
    print(f"Datos: {'TEFA real CONAPO 2023 (2,475 municipios) + escuelas DEMO' if real else 'DEMO'} · "
          f"recursos de la fundación SIMULADOS · fecha {FECHA_HOY}")
    print("(Bases temporales: la demo no modifica datos/.)")
    # carga el modelo de embeddings ahora, en silencio, para que no ensucie el paso del RAG
    with contextlib.redirect_stderr(io.StringIO()):
        from mexico_vivo.tools.rag import embed
        embed(["calentar"], es_consulta=True)

    from mexico_vivo.tools.contacto import (enviar_correo, estado_proceso, planear_proceso_contacto,
                                            registrar_seguimiento)
    from mexico_vivo.tools.datos_publicos import ficha_para_experto, municipios_sin_cobertura
    from mexico_vivo.tools.fundacion import (audit_proposal, calculate_intervention_cost,
                                             search_programs)
    from mexico_vivo.tools.rag import buscar_fecundidad

    print(f'\nPetición del usuario: "Propón una intervención en {estado} y prepara el primer contacto."')

    # ------------------------------------------------------------------ Evaluador
    titulo("1. EVALUADOR (Meyer) — ¿a qué municipio ir?")
    paso("Evaluador", f"municipios_sin_cobertura(estado={estado!r}, top_n=3)")
    rank = municipios_sin_cobertura(estado, 3)
    if rank["status"] != "ok":
        sys.exit(f"Sin candidatos: {rank}")
    for m in rank["municipios"]:
        print(f"   {m['puntaje_prioridad']:.3f}  {m['municipio']} ({m['cve_mun']})  TEFA {m['tef_adolescente']:.1f}  "
              f"escuelas {m['n_escuelas']}  desglose {m['desglose']}")
    cve = rank["municipios"][0]["cve_mun"]

    paso("Evaluador", f"buscar_fecundidad('fecundidad adolescente en {estado}', estado, tipo='estado')  [RAG]")
    ctx = buscar_fecundidad(f"fecundidad adolescente en {estado}", estado, "estado", k=1)
    if ctx["status"] == "ok":
        print(textwrap.indent(textwrap.fill(ctx["resultados"][0]["texto"][:500] + "…", 74), "   "))
    else:
        print(f"   (RAG no disponible: {ctx.get('mensaje', ctx['status'])})")

    paso("Evaluador", f"ficha_para_experto({cve!r})   → state['candidatos']")
    ficha = ficha_para_experto(cve)
    muestra({k: ficha[k] for k in ("municipio", "estado", "tef_adolescente", "n_escuelas", "n_alumnos",
                                   "escuelas_con_internet", "programas_gobierno")})

    # ------------------------------------------------------------------ Experto
    titulo("2. EXPERTO DE LA FUNDACIÓN (Iker) — ¿qué programa y con qué recursos?")
    necesidad = ("educación sexual integral en secundarias y bachilleratos, "
                 + ("con internet" if ficha["escuelas_con_internet"] == ficha["n_escuelas"] else "conectividad limitada"))
    paso("Experto", f"search_programs({necesidad!r})  [RAG]")
    progs = search_programs(necesidad, k=3)
    for p in progs.get("programas", progs.get("resultados", []))[:3]:
        print(f"   - {p.get('program_id')}: {p.get('nombre', p.get('name', ''))}")

    def auditar(programa_id: str, escuelas: list[dict]) -> dict:
        n_inet = sum(e["tiene_internet"] for e in escuelas)
        paso("Experto", f"audit_proposal(..., program_id={programa_id!r}, n_escuelas={len(escuelas)}, "
                        f"n_alumnos={sum(e['alumnos'] for e in escuelas)}, con_internet={n_inet})")
        aud = audit_proposal(ficha["cve_mun"], ficha["municipio"], ficha["estado"], programa_id,
                             len(escuelas), sum(e["alumnos"] for e in escuelas), n_inet,
                             ficha["programas_gobierno"])
        v = aud["viabilidad"]
        fallas = [f"{c['recurso']}: {c['detalle']}" for c in v["checks"] if c["resultado"] != "OK"]
        print(f"   veredicto: {aud['veredicto_preliminar']}   (máx. escuelas viables: {v.get('max_escuelas_viables')})")
        for f in fallas or ["todos los recursos OK"]:
            print(f"   · {f}")
        return aud

    veredicto, programa, escuelas_plan = None, None, ficha["escuelas_objetivo"]
    reducciones = []
    for candidato in ("generacion_viva", "paress", "hablemos_de_sexo_y_amor"):
        aud = auditar(candidato, escuelas_plan)
        if aud["veredicto_preliminar"] == "APROBABLE":
            veredicto, programa = "APROBADO", candidato
            break
        maximo = aud["viabilidad"].get("max_escuelas_viables") or 0
        if maximo:
            reducciones.append((maximo, candidato, aud))
    if not programa and reducciones:
        # Como pide la instrucción del Experto: si no es viable, REDUCE el alcance y vuelve a auditar.
        maximo, candidato, aud = max(reducciones, key=lambda r: r[0])
        infra = next(c for c in aud["viabilidad"]["checks"] if c["recurso"] == "infraestructura")
        base = [e for e in escuelas_plan if e["tiene_internet"]] if infra["resultado"] == "FALLA" else escuelas_plan
        reducidas = base[:maximo]
        print(f"\n   ↻ Reduce el alcance de {candidato} a {len(reducidas)} escuela(s)"
              + (" con internet" if infra["resultado"] == "FALLA" else "") + " y vuelve a auditar.")
        if auditar(candidato, reducidas)["veredicto_preliminar"] == "APROBABLE":
            veredicto, programa, escuelas_plan = "APROBADO", candidato, reducidas
    if not programa:
        print("\n   DECISIÓN: RECHAZADO / REQUIERE INFORMACIÓN → el Contactador no actúa.")
        return

    n_esc, n_alum = len(escuelas_plan), sum(e["alumnos"] for e in escuelas_plan)
    paso("Experto", f"calculate_intervention_cost({programa!r}, {n_esc}, {n_alum})")
    costo = calculate_intervention_cost(programa, n_esc, n_alum)
    muestra({k: v for k, v in costo.items() if k != "origen"}, 600)
    print(f"\n   DECISIÓN: {veredicto} — {programa}   → state['revision_experto'] + exit_loop")

    # ------------------------------------------------------------------ Contactador
    titulo("3. CONTACTADOR (Elías) — proceso de contacto con aprobación humana")
    ccts = ",".join(e["cct"] for e in escuelas_plan[:2])
    paso("Contactador", f"planear_proceso_contacto({cve!r}, {programa!r}, {ccts!r})")
    plan = planear_proceso_contacto(cve, programa, ccts)
    for p in plan["pasos"]:
        print(f"   {p['orden']}. {p['tipo']:<18} {p['email']:<34} {p['motivo']}")
    for o in plan["omitidos"]:
        print(f"   ✗ {o['nombre']}: {o['motivo']}")

    primero = plan["pasos"][0]
    cuerpo = (f"Estimada dirección de {primero['nombre']}:\n\nLa Fundación México Vivo acompaña a escuelas "
              f"de {ficha['estado']} con programas de educación sexual integral. Nos gustaría proponerles "
              f"una reunión breve para conocer sus necesidades y presentarles el programa {programa}.\n\n"
              "Equipo de Vinculación, Fundación México Vivo")
    paso("Contactador", "enviar_correo(correo INVENTADO)   ← intento que debe bloquearse")
    muestra(enviar_correo("director.real@gmail.com", "escuela", cve, "Propuesta", cuerpo, programa))

    print("\n   👤 En adk web aquí aparece el botón de APROBAR / RECHAZAR. En la demo se aprueba:")
    paso("Contactador", f"enviar_correo({primero['email']!r}, ...)  [SIMULADO → salida/*.eml]")
    env = enviar_correo(primero["email"], primero["tipo"], cve, "Propuesta de colaboración — México Vivo",
                        cuerpo, programa)
    muestra(env)
    paso("Contactador", "registrar_seguimiento(contacto_id, 'respondio', ...)  👤")
    muestra(registrar_seguimiento(env["contacto_id"], "respondio", "La escuela pide una reunión"))
    paso("Contactador", f"estado_proceso({cve!r})")
    p = estado_proceso(cve)["procesos"][0]
    print(f"   proceso {p['proceso_id']}: etapa = {p['etapa']}, contactos = {len(p['contactos'])}")

    titulo("Fin de la demo")
    print(f"Correo simulado: {next((tmp / 'salida').glob('*.eml'))}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("estado", nargs="?", default="Chiapas")
    ap.add_argument("--real", action="store_true", help="usar la TEFA real de CONAPO (datos/crudos/)")
    a = ap.parse_args()
    main(a.estado, a.real)
