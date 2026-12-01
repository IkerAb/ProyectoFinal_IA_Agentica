"""Herramientas del CONTACTADOR (dueño: Elías).

Un PROCESO de contacto = (municipio, programa). Agrupa todos los correos que se mandan para
abrir esa intervención (escuela, gobierno municipal, centro de salud) y avanza por etapas:

    planeado → contactado → en_seguimiento → en_conversacion → acordado
                                                          └──→ rechazado

Las acciones que ESCRIBEN (enviar_correo, registrar_seguimiento) se registran en el agente con
FunctionTool(..., require_confirmation=True): ADK pausa y un humano aprueba o rechaza.

Defensas en código (no dependen de que el LLM obedezca):
  - el destinatario debe existir en el directorio del municipio (escuelas SEP o directorio
    institucional): un correo inventado se rechaza;
  - el programa debe existir en el catálogo verificado;
  - no se escribe dos veces a la misma dirección en DIAS_SIN_REPETIR días;
  - el cuerpo no puede llevar enlaces ni direcciones externas, cifras de dinero, datos internos
    ni texto con forma de instrucción (seguridad.revisar_correo); el asunto no admite saltos de
    línea (inyección de encabezados) y el nombre del .eml se sanea;
  - dentro de ADK, sólo se envía si state["revision_experto"] es un plan APROBADO que nombra ese
    municipio y ese programa (lo escribe registrar_decision del Experto).

El envío de correo es SIMULADO: se guarda un .eml en salida/ y una fila en fundacion.db/contactos.
Si algún día se conecta un SMTP real, sólo cambia _entregar().
"""

from datetime import date, datetime, timedelta
from email.message import EmailMessage

from ..config import FECHA_HOY, SALIDA_DIR
from ..db import consultar, ejecutar
from ..seguridad import nombre_archivo_seguro, revisar_correo
from .fundacion import _catalogo

_EMAIL_VALIDO = __import__("re").compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
TIPOS_DESTINATARIO = {"escuela", "gobierno_municipal", "gobierno_estatal", "universidad", "centro_salud"}
ESTATUS_SEGUIMIENTO = {"respondio", "sin_respuesta", "rechazo", "agendado"}
DIAS_SIN_REPETIR = 90
DIAS_PRIMER_SEGUIMIENTO = 7
# Orden del proceso: la escuela es el canal principal; el municipio y salud dan respaldo local.
ORDEN_CANAL = {"escuela": 1, "gobierno_municipal": 2, "centro_salud": 3, "universidad": 4,
               "gobierno_estatal": 5}
RANGO_ETAPA = {"planeado": 0, "contactado": 1, "en_seguimiento": 2, "en_conversacion": 3,
               "acordado": 4, "rechazado": 5}
ETAPA_POR_ESTATUS = {"respondio": "en_conversacion", "agendado": "acordado",
                     "sin_respuesta": "en_seguimiento", "rechazo": "rechazado"}


def _hoy() -> date:
    return date.fromisoformat(FECHA_HOY)


def _directorio(cve_mun: str) -> list[dict]:
    escuelas = consultar(
        """SELECT 'escuela' AS tipo, cct AS id, nombre, nivel, email, telefono, tiene_internet, alumnos
           FROM escuelas WHERE cve_mun = ? AND nivel IN ('secundaria', 'bachillerato')
           ORDER BY alumnos DESC""", (cve_mun,), base="publicos")
    inst = consultar(
        """SELECT tipo, NULL AS id, nombre, NULL AS nivel, email, telefono, fuente
           FROM directorio_institucional WHERE cve_mun = ?""", (cve_mun,), base="publicos")
    return escuelas + inst


# ================================================================ lectura
def directorio_contactos(cve_mun: str) -> dict:
    """Instituciones de un municipio a las que SÍ se puede escribir (los únicos correos válidos).

    Úsala antes de redactar: el correo del destinatario tiene que salir de aquí.

    Args:
        cve_mun: Clave INEGI de 5 dígitos.

    Returns:
        dict con 'contactos': tipo (escuela | gobierno_municipal | centro_salud | ...), id (cct de
        la escuela), nombre, email, teléfono. Las entradas sin email no se pueden contactar por correo.
    """
    filas = _directorio(cve_mun)
    if not filas:
        return {"status": "vacio", "mensaje": f"No hay instituciones registradas para {cve_mun!r}."}
    return {"status": "ok", "cve_mun": cve_mun, "contactos": filas,
            "sin_email": sum(1 for f in filas if not f.get("email"))}


def historial_contactos(cve_mun: str = "", destinatario: str = "") -> dict:
    """Contactos previos (para no escribir dos veces a la misma institución).

    Args:
        cve_mun: Clave del municipio (vacío = todos).
        destinatario: Correo del destinatario (vacío = todos).

    Returns:
        dict con los últimos 20 contactos que coinciden.
    """
    filas = consultar(
        """SELECT contacto_id, proceso_id, fecha, destinatario, tipo_destinatario, cve_mun,
                  programa_id, asunto, estatus, seguimiento_programado
           FROM contactos WHERE (? = '' OR cve_mun = ?) AND (? = '' OR lower(destinatario) = lower(?))
           ORDER BY fecha DESC LIMIT 20""",
        (cve_mun, cve_mun, destinatario, destinatario))
    return {"status": "ok" if filas else "vacio", "contactos": filas}


def planear_proceso_contacto(cve_mun: str, programa_id: str, ccts: str = "") -> dict:
    """Arma el PROCESO de contacto para una intervención aprobada: a quién escribir, en qué orden y
    cuándo dar seguimiento. No envía nada.

    Orden: 1) escuelas objetivo (canal principal), 2) gobierno municipal (aval local),
    3) centro de salud (canalización de casos). Omite a quien ya se contactó en los últimos
    90 días y a quien no tiene correo.

    Args:
        cve_mun: Clave INEGI de 5 dígitos.
        programa_id: Programa aprobado por el Experto (p. ej. "generacion_viva").
        ccts: CCT de las escuelas objetivo separados por coma (los del plan del Experto).
              Vacío = las 3 escuelas con más alumnos.

    Returns:
        dict con 'pasos' (orden, tipo, nombre, email, motivo), 'omitidos' y fechas de seguimiento.
    """
    if programa_id not in _catalogo():
        return {"status": "error", "mensaje": f"Programa {programa_id!r} no está en el catálogo.",
                "programas_validos": sorted(_catalogo())}
    directorio = _directorio(cve_mun)
    if not directorio:
        return {"status": "error", "mensaje": f"No hay directorio para {cve_mun!r}."}
    objetivo = {c.strip() for c in ccts.split(",") if c.strip()}
    escuelas = [d for d in directorio if d["tipo"] == "escuela"]
    escuelas = [e for e in escuelas if e["id"] in objetivo] if objetivo else escuelas[:3]
    candidatos = escuelas + [d for d in directorio if d["tipo"] != "escuela"]

    desde = (_hoy() - timedelta(days=DIAS_SIN_REPETIR)).isoformat()
    ya = {r["destinatario"].lower() for r in consultar(
        "SELECT destinatario FROM contactos WHERE fecha >= ?", (desde,))}
    pasos, omitidos = [], []
    for d in sorted(candidatos, key=lambda d: ORDEN_CANAL.get(d["tipo"], 9)):
        if not d.get("email"):
            omitidos.append({"nombre": d["nombre"], "motivo": f"sin correo; teléfono: {d.get('telefono') or 'no disponible'}"})
        elif d["email"].lower() in ya:
            omitidos.append({"nombre": d["nombre"], "motivo": f"ya contactado en los últimos {DIAS_SIN_REPETIR} días"})
        else:
            motivo = {"escuela": "canal principal: la intervención se implementa en la escuela",
                      "gobierno_municipal": "aval local y coordinación con el municipio",
                      "centro_salud": "canalización de casos y vínculo con servicios de salud"}.get(
                          d["tipo"], "respaldo institucional")
            pasos.append({"orden": len(pasos) + 1, "tipo": d["tipo"], "id": d.get("id"),
                          "nombre": d["nombre"], "email": d["email"], "motivo": motivo})
    if objetivo - {e["id"] for e in escuelas}:
        omitidos.append({"nombre": ", ".join(sorted(objetivo - {e['id'] for e in escuelas})),
                         "motivo": "CCT no encontrado en el directorio del municipio"})
    seguimiento = (_hoy() + timedelta(days=DIAS_PRIMER_SEGUIMIENTO)).isoformat()
    return {"status": "ok" if pasos else "vacio", "cve_mun": cve_mun, "programa_id": programa_id,
            "pasos": pasos, "omitidos": omitidos, "primer_seguimiento": seguimiento,
            "nota": "Cada envío requiere aprobación humana por separado."}


def estado_proceso(cve_mun: str = "", programa_id: str = "") -> dict:
    """Estado de los procesos de contacto (etapa y correos de cada uno).

    Args:
        cve_mun: Clave del municipio (vacío = todos).
        programa_id: Programa (vacío = todos).

    Returns:
        dict con 'procesos', cada uno con su etapa y sus contactos.
    """
    procs = consultar(
        """SELECT * FROM procesos_contacto WHERE (? = '' OR cve_mun = ?) AND (? = '' OR programa_id = ?)
           ORDER BY actualizado DESC LIMIT 20""", (cve_mun, cve_mun, programa_id, programa_id))
    for p in procs:
        p["contactos"] = consultar(
            """SELECT contacto_id, fecha, destinatario, tipo_destinatario, estatus, seguimiento_programado
               FROM contactos WHERE proceso_id = ? ORDER BY fecha""", (p["proceso_id"],))
    return {"status": "ok" if procs else "vacio", "procesos": procs}


def contactos_pendientes(dias_sin_respuesta: int = DIAS_PRIMER_SEGUIMIENTO) -> dict:
    """Contactos enviados que ya pasaron su fecha de seguimiento sin respuesta registrada.

    Args:
        dias_sin_respuesta: Días desde el envío para considerarlo pendiente (default 7).

    Returns:
        dict con 'pendientes' (contacto_id, destinatario, fecha, días transcurridos).
    """
    limite = (_hoy() - timedelta(days=max(0, int(dias_sin_respuesta)))).isoformat()
    filas = consultar(
        """SELECT contacto_id, proceso_id, fecha, destinatario, tipo_destinatario, cve_mun, programa_id
           FROM contactos WHERE estatus IN ('enviado', 'sin_respuesta') AND substr(fecha, 1, 10) <= ?
           ORDER BY fecha""", (limite,))
    for f in filas:
        f["dias"] = (_hoy() - date.fromisoformat(f["fecha"][:10])).days
    return {"status": "ok" if filas else "vacio", "pendientes": filas}


# ================================================================ escritura (aprobación humana)
def _entregar(msg: EmailMessage) -> str:
    SALIDA_DIR.mkdir(exist_ok=True)
    ruta = SALIDA_DIR / f"{datetime.now():%Y%m%d_%H%M%S}_{nombre_archivo_seguro(msg['To'].replace('@', '_at_'))}.eml"
    ruta.write_bytes(bytes(msg))
    return str(ruta.name)


def _proceso(cve_mun: str, programa_id: str) -> int:
    abiertos = consultar(
        """SELECT proceso_id FROM procesos_contacto WHERE cve_mun = ? AND programa_id = ?
             AND etapa NOT IN ('rechazado', 'acordado') ORDER BY proceso_id DESC LIMIT 1""",
        (cve_mun, programa_id))
    if abiertos:
        return abiertos[0]["proceso_id"]
    return ejecutar(
        """INSERT INTO procesos_contacto (cve_mun, programa_id, fecha_inicio, etapa, actualizado)
           VALUES (?, ?, ?, 'planeado', ?)""", (cve_mun, programa_id, FECHA_HOY, FECHA_HOY))


def _plan_aprobado(tool_context, cve_mun: str, programa_id: str) -> str | None:
    """None si el estado de la sesión trae un plan APROBADO para ese municipio y programa;
    si no, el motivo del bloqueo. Sin tool_context (llamada directa, pruebas) no se verifica."""
    if tool_context is None:
        return None
    plan = tool_context.state.get("revision_experto") or ""
    if not plan.strip():
        return "No hay plan del Experto en esta sesión: no se puede abrir un contacto nuevo sin un plan APROBADO."
    if not plan.lstrip().startswith("DECISIÓN: APROBADO"):
        return f"El plan del Experto no está aprobado ({plan.strip().splitlines()[0][:60]})."
    if cve_mun not in plan or programa_id not in plan:
        return (f"El plan aprobado no corresponde a {cve_mun} / {programa_id}: "
                "sólo se puede contactar por el municipio y programa que aprobó el Experto.")
    return None


def _validar_envio(destinatario: str, tipo_destinatario: str, cve_mun: str, asunto: str,
                   cuerpo: str, programa_id: str, tool_context=None) -> dict | None:
    """Todas las validaciones de un envío. None si puede salir; si no, el dict de error.
    La usan enviar_correo (al ejecutar) y prevalidar_envio (ANTES de pedir aprobación humana)."""
    if (motivo := _plan_aprobado(tool_context, cve_mun, programa_id)) is not None:
        return {"status": "error", "mensaje": motivo}
    if tipo_destinatario not in TIPOS_DESTINATARIO:
        return {"status": "error", "mensaje": f"tipo_destinatario inválido; usa uno de {sorted(TIPOS_DESTINATARIO)}"}
    if programa_id not in _catalogo():
        return {"status": "error", "mensaje": f"programa_id {programa_id!r} no está en el catálogo verificado.",
                "programas_validos": sorted(_catalogo())}
    if not asunto.strip() or len(cuerpo.strip()) < 80:
        return {"status": "error", "mensaje": "asunto vacío o cuerpo demasiado corto para un primer contacto."}
    if (motivo := revisar_correo(asunto, cuerpo, destinatario)) is not None:
        return {"status": "error", "mensaje": motivo}

    validos = {d["email"].strip().lower(): d for d in _directorio(cve_mun)
               if d.get("email") and _EMAIL_VALIDO.fullmatch(d["email"].strip())}
    entrada = validos.get(destinatario.strip().lower())
    if entrada is None:
        return {"status": "error",
                "mensaje": f"{destinatario!r} no está en el directorio del municipio {cve_mun}. "
                           "Sólo se puede escribir a correos de directorio_contactos; no inventes correos."}
    if entrada["tipo"] != tipo_destinatario:
        return {"status": "error",
                "mensaje": f"{destinatario} está registrado como {entrada['tipo']!r}, no {tipo_destinatario!r}."}
    desde = (_hoy() - timedelta(days=DIAS_SIN_REPETIR)).isoformat()
    previo = consultar("SELECT contacto_id, fecha FROM contactos WHERE lower(destinatario) = lower(?) AND fecha >= ?",
                       (destinatario, desde))
    if previo:
        return {"status": "error", "mensaje": f"Ya se contactó a {destinatario} el {previo[0]['fecha'][:10]} "
                                             f"(contacto {previo[0]['contacto_id']}). Usa registrar_seguimiento."}
    return None


def enviar_correo(destinatario: str, tipo_destinatario: str, cve_mun: str,
                  asunto: str, cuerpo: str, programa_id: str, tool_context=None) -> dict:
    """Envía el correo de primer contacto y lo registra en su proceso. REQUIERE APROBACIÓN HUMANA.

    Args:
        destinatario: Correo electrónico, tal como aparece en directorio_contactos.
        tipo_destinatario: escuela | gobierno_municipal | gobierno_estatal | universidad | centro_salud.
        cve_mun: Clave del municipio al que corresponde el contacto.
        asunto: Asunto del correo.
        cuerpo: Texto completo del correo.
        programa_id: Programa aprobado por el Experto, p. ej. "generacion_viva".

    Returns:
        dict con status, contacto_id, proceso_id y fecha de seguimiento.
    """
    if (error := _validar_envio(destinatario, tipo_destinatario, cve_mun, asunto, cuerpo,
                                programa_id, tool_context)) is not None:
        return error

    msg = EmailMessage()
    msg["From"] = "contacto@mexicovivo.example"   # dominio de ejemplo: el envío es simulado
    msg["To"] = destinatario
    msg["Subject"] = asunto
    msg.set_content(cuerpo)
    archivo = _entregar(msg)

    proceso_id = _proceso(cve_mun, programa_id)
    seguimiento = (_hoy() + timedelta(days=DIAS_PRIMER_SEGUIMIENTO)).isoformat()
    contacto_id = ejecutar(
        """INSERT INTO contactos (proceso_id, fecha, destinatario, tipo_destinatario, cve_mun,
                                  programa_id, asunto, cuerpo, estatus, archivo, seguimiento_programado)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'enviado', ?, ?)""",
        (proceso_id, f"{FECHA_HOY}T{datetime.now():%H:%M:%S}", destinatario, tipo_destinatario,
         cve_mun, programa_id, asunto, cuerpo, archivo, seguimiento))
    ejecutar("UPDATE procesos_contacto SET etapa = 'contactado', actualizado = ? "
             "WHERE proceso_id = ? AND etapa = 'planeado'", (FECHA_HOY, proceso_id))
    return {"status": "ok", "contacto_id": contacto_id, "proceso_id": proceso_id,
            "archivo": archivo, "seguimiento_programado": seguimiento,
            "nota": "Envío SIMULADO: el correo se guardó en salida/, no salió a internet."}


def registrar_seguimiento(contacto_id: int, estatus: str, nota: str) -> dict:
    """Actualiza el estatus de un contacto y la etapa de su proceso. REQUIERE APROBACIÓN.

    Args:
        contacto_id: Id del contacto.
        estatus: "respondio" | "sin_respuesta" | "rechazo" | "agendado".
        nota: Nota breve del seguimiento.

    Returns:
        dict con status y la etapa nueva del proceso.
    """
    if estatus not in ESTATUS_SEGUIMIENTO:
        return {"status": "error", "mensaje": f"estatus inválido; usa uno de {sorted(ESTATUS_SEGUIMIENTO)}"}
    c = consultar("SELECT proceso_id FROM contactos WHERE contacto_id = ?", (contacto_id,))
    if not c:
        return {"status": "error", "mensaje": f"No existe el contacto {contacto_id}."}
    proximo = ((_hoy() + timedelta(days=DIAS_PRIMER_SEGUIMIENTO)).isoformat()
               if estatus == "sin_respuesta" else None)
    ejecutar("UPDATE contactos SET estatus = ?, nota = ?, seguimiento_programado = ? WHERE contacto_id = ?",
             (estatus, nota, proximo, contacto_id))

    proceso_id = c[0]["proceso_id"]
    etapa = ETAPA_POR_ESTATUS[estatus]
    if estatus == "rechazo":   # el proceso sólo se cierra si ya nadie más sigue activo
        activos = consultar("""SELECT 1 FROM contactos WHERE proceso_id = ? AND contacto_id != ?
                               AND estatus != 'rechazo'""", (proceso_id, contacto_id))
        etapa = "en_seguimiento" if activos else "rechazado"
    actual = consultar("SELECT etapa FROM procesos_contacto WHERE proceso_id = ?", (proceso_id,))
    if actual and etapa != "rechazado" and RANGO_ETAPA[actual[0]["etapa"]] > RANGO_ETAPA[etapa]:
        etapa = actual[0]["etapa"]   # un "sin respuesta" de otra institución no hace retroceder el proceso
    if proceso_id is not None:
        ejecutar("UPDATE procesos_contacto SET etapa = ?, actualizado = ? WHERE proceso_id = ?",
                 (etapa, FECHA_HOY, proceso_id))
    return {"status": "ok", "contacto_id": contacto_id, "etapa_proceso": etapa,
            "proximo_seguimiento": proximo}


def prevalidar_envio(tool, args, tool_context):
    """before_tool_callback del Contactador: corre las validaciones de enviar_correo ANTES de que
    ADK pida la aprobación humana. Así el humano nunca ve (ni puede aprobar por error) un correo a
    una dirección inventada, sin plan aprobado, con cifras internas o con texto inyectado."""
    if getattr(tool, "name", "") != "enviar_correo":
        return None
    campos = ("destinatario", "tipo_destinatario", "cve_mun", "asunto", "cuerpo", "programa_id")
    if any(not isinstance(args.get(c), str) for c in campos):
        return {"status": "error", "mensaje": f"Faltan argumentos de texto: {', '.join(campos)}."}
    error = _validar_envio(*(args[c] for c in campos), tool_context=tool_context)
    if error is not None:
        return {**error, "nota": "No se pidió aprobación humana: el correo no pasa las validaciones. "
                                 "Corrígelo (sin inventar datos) o explica al usuario por qué no se puede."}
    return None
