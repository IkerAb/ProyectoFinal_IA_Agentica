"""Herramientas del EVALUADOR (dueño: Meyer) sobre datos públicos.

Fuente: datos/publicos.db, construida por scripts/preparar_datos_publicos.py a partir de
  - CONAPO: tasa específica de fecundidad adolescente por municipio 2023
  - CONAPO: índice de marginación municipal
  - SEP: catálogo de centros de trabajo (escuelas, con internet/computadoras)
  - Directorio de Centros Amigables (tabla servicios_gobierno; el PDF completo va por RAG)

Estas funciones se registran en servidor_mcp.py y el Evaluador las consume por MCP.
Reglas: herramientas específicas (no SQL libre), regresar poco (top N, columnas útiles).
"""

import re
import unicodedata

from ..db import consultar


def municipios_prioritarios(estado: str = "", top_n: int = 10) -> dict:
    """Lista los municipios con mayor tasa de fecundidad adolescente, con su marginación.

    Úsala para encontrar candidatos de intervención. Filtra por estado si el usuario lo pide.

    Args:
        estado: Nombre del estado (p. ej. "Chiapas"). Vacío = todo el país.
        top_n: Cuántos municipios regresar (máximo 25).

    Returns:
        dict con 'municipios': cve_mun, municipio, estado, tef_adolescente, grado_marginacion.
    """
    top_n = max(1, min(int(top_n), 25))
    sql = """SELECT cve_mun, municipio, estado, region, poblacion_15_19, tef_adolescente, nivel_tefa,
                    indice_marginacion, grado_marginacion
             FROM municipios
             WHERE (? = '' OR estado LIKE ?)
             ORDER BY tef_adolescente DESC LIMIT ?"""
    filas = consultar(sql, (estado, f"%{estado}%", top_n), base="publicos")
    if not filas:
        return {"status": "vacio", "mensaje": f"No hay municipios para estado={estado!r}."}
    return {"status": "ok", "municipios": filas}


def perfil_municipio(cve_mun: str) -> dict:
    """Ficha de un municipio: fecundidad adolescente, marginación y resumen de sus escuelas.

    Args:
        cve_mun: Clave INEGI de 5 dígitos (entidad + municipio), p. ej. "07089".

    Returns:
        dict con los indicadores del municipio y conteos de escuelas por nivel y conectividad.
    """
    mun = consultar("SELECT * FROM municipios WHERE cve_mun = ?", (cve_mun,), base="publicos")
    if not mun:
        return {"status": "error", "mensaje": f"No existe el municipio {cve_mun!r}."}
    escuelas = consultar(
        """SELECT nivel, COUNT(*) AS escuelas, SUM(alumnos) AS alumnos,
                  SUM(tiene_internet) AS con_internet, SUM(tiene_computadoras) AS con_computadoras
           FROM escuelas WHERE cve_mun = ? GROUP BY nivel""",
        (cve_mun,), base="publicos",
    )
    return {"status": "ok", "municipio": mun[0], "escuelas_por_nivel": escuelas}


def escuelas_municipio(cve_mun: str, nivel: str = "secundaria", limite: int = 15) -> dict:
    """Escuelas de un municipio con sus características (para decidir programa o proponer alternativas).

    No regresa correos ni teléfonos: los datos de contacto son del Contactador (mínimo privilegio).

    Args:
        cve_mun: Clave INEGI de 5 dígitos.
        nivel: "secundaria", "bachillerato" o "" para todos.
        limite: Máximo de escuelas a regresar (máximo 30).

    Returns:
        dict con 'escuelas': cct, nombre, nivel, sostenimiento, localidad, alumnos, tiene_internet,
        tiene_computadoras.
    """
    limite = max(1, min(int(limite), 30))
    filas = consultar(
        """SELECT cct, nombre, nivel, sostenimiento, localidad, alumnos,
                  tiene_internet, tiene_computadoras
           FROM escuelas WHERE cve_mun = ? AND (? = '' OR nivel = ?)
           ORDER BY alumnos DESC LIMIT ?""",
        (cve_mun, nivel, nivel, limite), base="publicos",
    )
    return {"status": "ok" if filas else "vacio", "escuelas": filas}



# ------------------------------------------------------------------ cobertura y priorización
NIVELES_OBJETIVO = ("secundaria", "bachillerato")
PESOS = {"necesidad_tef": 0.5, "marginacion": 0.3, "escuelas": 0.2}
PENALIZACION_COBERTURA = 0.35   # restar al puntaje si ya hay Centro Amigable / programa de gobierno


def _servicios(cve_mun: str) -> list[dict]:
    return consultar("""SELECT tipo, nombre, institucion, localidad, fuente, origen
                        FROM servicios_gobierno WHERE cve_mun = ?""", (cve_mun,), base="publicos")


def cobertura_gobierno(cve_mun: str) -> dict:
    """Servicios y programas del GOBIERNO que ya existen en un municipio (Centros Amigables, etc.).

    Úsala para no duplicar esfuerzos: México Vivo complementa al gobierno, no lo repite.
    Complementa con buscar_centros_amigables (RAG del PDF) para citar la página del directorio.

    Args:
        cve_mun: Clave INEGI de 5 dígitos.

    Returns:
        dict con 'servicios' (tipo, nombre, institución, fuente) y 'tiene_cobertura' (bool).
        Si la tabla está vacía para el municipio, 'tiene_cobertura' es False pero hay que
        confirmarlo en el RAG antes de afirmarlo.
    """
    if not consultar("SELECT 1 FROM municipios WHERE cve_mun = ?", (cve_mun,), base="publicos"):
        return {"status": "error", "mensaje": f"No existe el municipio {cve_mun!r}."}
    srv = _servicios(cve_mun)
    return {"status": "ok", "cve_mun": cve_mun, "tiene_cobertura": bool(srv), "servicios": srv,
            "nota": "Sin registros en la tabla estructurada; confírmalo con buscar_centros_amigables."
                    if not srv else "Cita la fuente al reportarlo."}


def _resumen_escuelas(cve_mun: str) -> dict:
    r = consultar(
        f"""SELECT COUNT(*) AS n_escuelas, COALESCE(SUM(alumnos), 0) AS n_alumnos,
                   COALESCE(SUM(tiene_internet), 0) AS escuelas_con_internet,
                   COALESCE(SUM(tiene_computadoras), 0) AS escuelas_con_computadoras
            FROM escuelas WHERE cve_mun = ? AND nivel IN ({",".join("?" * len(NIVELES_OBJETIVO))})""",
        (cve_mun, *NIVELES_OBJETIVO), base="publicos")[0]
    # Catálogo SEP 2026 sin estadística 911: alumnos/internet/computadoras en 0 = DESCONOCIDO.
    r["alumnos_desconocidos"] = r["n_escuelas"] > 0 and r["n_alumnos"] == 0
    if r["alumnos_desconocidos"]:
        r["escuelas_con_internet"] = r["escuelas_con_computadoras"] = -1
    return r


def _vista_escuela(e: dict) -> dict:
    """Escuela para mostrar: sin estadística 911 (alumnos = 0), alumnos/internet van como None."""
    if (e.get("alumnos") or 0) > 0:
        return e
    return {**e, **{k: None for k in ("alumnos", "tiene_internet", "tiene_computadoras") if k in e}}


GRADOS_MARGINACION = {"muy bajo": 0, "bajo": 1, "medio": 2, "alto": 3, "muy alto": 4}


def _grado(f: dict) -> int | None:
    """Grado de marginación como número (mayor = más marginado); None si no hay dato."""
    return GRADOS_MARGINACION.get(str(f.get("grado_marginacion") or "").strip().lower())


def _puntajes(filas: list[dict]) -> list[dict]:
    """Puntaje 0-1 calculado en Python (el LLM no inventa la priorización). Se normaliza dentro
    del conjunto de municipios evaluados."""
    def norm(vals):
        vals = [v for v in vals if v is not None]
        lo, hi = (min(vals), max(vals)) if vals else (0, 1)
        return lambda v: 0.0 if v is None or hi == lo else (v - lo) / (hi - lo)

    n_tef = norm([f["tef_adolescente"] for f in filas])
    # Marginación por GRADO (Muy bajo=0 … Muy alto=4), no por el índice crudo: en el IMM 2020 de
    # CONAPO un índice MÁS ALTO significa MENOS marginación, al revés que en los datos demo.
    # El grado tiene el mismo sentido en ambas fuentes.
    n_mar = norm([_grado(f) for f in filas])
    n_esc = norm([min(f["n_escuelas"], 10) for f in filas])
    for f in filas:
        base = (PESOS["necesidad_tef"] * n_tef(f["tef_adolescente"])
                + PESOS["marginacion"] * n_mar(_grado(f))
                + PESOS["escuelas"] * n_esc(min(f["n_escuelas"], 10)))
        pen = PENALIZACION_COBERTURA if f["cobertura_gobierno"] else 0.0
        f["puntaje_prioridad"] = round(max(base - pen, 0.0), 3)
        f["desglose"] = {"tef": round(n_tef(f["tef_adolescente"]), 2),
                         "marginacion": round(n_mar(_grado(f)), 2),
                         "escuelas": round(n_esc(min(f["n_escuelas"], 10)), 2),
                         "penalizacion_cobertura": pen}
    return filas


def municipios_sin_cobertura(estado: str = "", top_n: int = 5, incluir_cubiertos: bool = False) -> dict:
    """Ranking de municipios para intervenir: necesidad alta, sin cobertura del gobierno y con escuelas.

    Es la herramienta principal para PROPONER candidatos. Calcula un puntaje_prioridad (0-1):
    50 % tasa de fecundidad adolescente, 30 % marginación, 20 % escuelas secundaria/bachillerato,
    menos una penalización si ya hay Centro Amigable o programa de gobierno. Descarta municipios
    sin escuelas de nivel secundaria/bachillerato (no hay dónde implementar).

    Args:
        estado: Estado (p. ej. "Oaxaca"). Vacío = todo el país.
        top_n: Cuántos regresar (máximo 15).
        incluir_cubiertos: True para incluir también municipios con cobertura de gobierno.

    Returns:
        dict con 'municipios' ordenados por puntaje_prioridad, con desglose del puntaje.
    """
    top_n = max(1, min(int(top_n), 15))
    filas = consultar(
        f"""SELECT m.cve_mun, m.municipio, m.estado, m.tef_adolescente, m.indice_marginacion,
                   m.grado_marginacion,
                   (SELECT COUNT(*) FROM escuelas e WHERE e.cve_mun = m.cve_mun
                      AND e.nivel IN ({",".join("?" * len(NIVELES_OBJETIVO))})) AS n_escuelas,
                   (SELECT COUNT(*) FROM servicios_gobierno s WHERE s.cve_mun = m.cve_mun) AS cobertura_gobierno
            FROM municipios m WHERE (? = '' OR m.estado LIKE ?)""",
        (*NIVELES_OBJETIVO, estado, f"%{estado}%"), base="publicos")
    if not filas:
        return {"status": "vacio", "mensaje": f"No hay municipios para estado={estado!r}."}
    descartados_sin_escuelas = sum(1 for f in filas if f["n_escuelas"] == 0)
    filas = _puntajes([f for f in filas if f["n_escuelas"] > 0])
    for f in filas:
        f["cobertura_gobierno"] = bool(f["cobertura_gobierno"])
    if not incluir_cubiertos:
        filas = [f for f in filas if not f["cobertura_gobierno"]]
    filas.sort(key=lambda f: f["puntaje_prioridad"], reverse=True)
    return {"status": "ok" if filas else "vacio", "municipios": filas[:top_n],
            "descartados_sin_escuelas": descartados_sin_escuelas,
            "criterio": "puntaje = 0.5·TEF + 0.3·marginación + 0.2·escuelas (normalizados) − 0.35 si hay cobertura"}


def comparar_municipios(cves: str) -> dict:
    """Compara de 2 a 5 municipios lado a lado (necesidad, cobertura, escuelas, conectividad).

    Args:
        cves: Claves INEGI separadas por coma, p. ej. "07001,07005,20003".

    Returns:
        dict con 'comparacion' ordenada por puntaje_prioridad y 'no_encontrados'.
    """
    claves = [c.strip() for c in cves.split(",") if c.strip()][:5]
    if len(claves) < 2:
        return {"status": "error", "mensaje": "Da al menos 2 claves separadas por coma."}
    filas, faltan = [], []
    for cve in claves:
        m = consultar("""SELECT cve_mun, municipio, estado, tef_adolescente, indice_marginacion,
                                grado_marginacion FROM municipios WHERE cve_mun = ?""",
                      (cve,), base="publicos")
        if not m:
            faltan.append(cve)
            continue
        f = {**m[0], **_resumen_escuelas(cve)}
        f["cobertura_gobierno"] = bool(_servicios(cve))
        filas.append(f)
    if len(filas) >= 2:
        filas = sorted(_puntajes(filas), key=lambda f: f["puntaje_prioridad"], reverse=True)
    return {"status": "ok" if filas else "error", "comparacion": filas, "no_encontrados": faltan}


def ficha_para_experto(cve_mun: str, cct: str = "") -> dict:
    """Resumen de un municipio en el formato EXACTO que necesita el Experto para auditar.

    Úsala para cada candidato final: regresa los argumentos de audit_proposal (n_escuelas,
    n_alumnos, escuelas_con_internet, programas_gobierno) para que el Experto no tenga que adivinar.

    Args:
        cve_mun: Clave INEGI de 5 dígitos.
        cct: CCT de la escuela que hizo la solicitud. Si se da, los conteos (n_escuelas=1,
            n_alumnos, escuelas_con_internet) son sólo de esa escuela; escuelas_con_internet = -1
            significa desconocido (catálogo SEP sin estadística 911).

    Returns:
        dict con cve_mun, municipio, estado, tef_adolescente, grado_marginacion, n_escuelas,
        n_alumnos, escuelas_con_internet, programas_gobierno (texto) y escuelas_objetivo (cct).
    """
    m = consultar("SELECT * FROM municipios WHERE cve_mun = ?", (cve_mun,), base="publicos")
    if not m:
        return {"status": "error", "mensaje": f"No existe el municipio {cve_mun!r}."}
    m = m[0]
    srv = _servicios(cve_mun)
    if cct:
        esc = consultar("""SELECT cct, nombre, nivel, alumnos, tiene_internet, tiene_computadoras
                           FROM escuelas WHERE cct = ? AND cve_mun = ?""",
                        (_normalizar_cct(cct), cve_mun), base="publicos")
        if not esc:
            return {"status": "error",
                    "mensaje": f"La escuela {cct!r} no pertenece al municipio {cve_mun!r}."}
        e = esc.pop()
        con_911 = (e["alumnos"] or 0) > 0
        resumen = {"n_escuelas": 1, "n_alumnos": e["alumnos"] or 0,
                   "escuelas_con_internet": e["tiene_internet"] if con_911 else -1,
                   "escuelas_con_computadoras": e["tiene_computadoras"] if con_911 else -1,
                   "alumnos_desconocidos": not con_911}
        escuelas = [_vista_escuela({k: e[k] for k in ("cct", "nombre", "nivel", "alumnos",
                                                       "tiene_internet")})]
    else:
        resumen = _resumen_escuelas(cve_mun)
        escuelas = consultar(
            f"""SELECT cct, nombre, nivel, alumnos, tiene_internet FROM escuelas
                WHERE cve_mun = ? AND nivel IN ({",".join("?" * len(NIVELES_OBJETIVO))})
                ORDER BY alumnos DESC LIMIT 10""", (cve_mun, *NIVELES_OBJETIVO), base="publicos")
        escuelas = [_vista_escuela(e) for e in escuelas]
    return {"status": "ok", "cve_mun": cve_mun, "municipio": m["municipio"], "estado": m["estado"],
            "tef_adolescente": m["tef_adolescente"], "nivel_tefa": m.get("nivel_tefa"),
            "region": m.get("region"), "grado_marginacion": m["grado_marginacion"],
            **resumen,
            "programas_gobierno": "; ".join(f"{s['tipo']}: {s['nombre']} ({s['institucion']})"
                                            for s in srv),
            "escuelas_objetivo": escuelas,
            "fuentes": "CONAPO 2023 (fecundidad), CONAPO (marginación), SEP (escuelas), "
                       "Directorio de Centros Amigables (gobierno)"}


# ------------------------------------------------------------------ solicitudes de escuelas
# El proceso real de México Vivo: una escuela pide una jornada o taller de Generación Viva y hay que
# decidir si se atiende, con qué prioridad, o si se escala. Las reglas viven en funciones puras
# (probadas sin base de datos); evaluar_solicitud sólo consulta publicos.db y delega la decisión.

# Subtipo del CCT (posiciones 4-5) → nivel. Sale del cruce del catálogo SEP 2026 real; sólo se
# incluyen subtipos 100 % de un nivel ("BA" y "MS" son mixtos y se dejan fuera).
TIPOS_CCT = {
    **dict.fromkeys(("ES", "ST", "TV", "SC", "BS"), "secundaria"),
    **dict.fromkeys(("BH", "CB", "CT", "ET", "PT", "TA", "TC", "TH", "TK"), "bachillerato"),
    **dict.fromkeys(("PR", "PB"), "primaria"),
    **dict.fromkeys(("JN", "CC", "NM"), "preescolar"),
    **dict.fromkeys(("DI", "EI", "IN"), "inicial"),
    **dict.fromkeys(("SU", "NL"), "superior"),
    "ML": "educación especial (CAM)",
    **dict.fromkeys(("BT", "IC"), "formación para el trabajo"),
}
_FORMATO_CCT = re.compile(r"^\d{2}[A-Z]{3}\d{4}[A-Z]$")
UMBRALES_PRIORIDAD = (("alta", 2 / 3), ("media", 1 / 3))   # percentil nacional de necesidad
_UN_ESCALON_ABAJO = {"alta": "media", "media": "baja", "baja": "baja"}   # si ya hay cobertura
TOLERANCIA_ALUMNOS = 0.5      # diferencia relativa a partir de la cual el dato declarado no cuadra
_SINONIMOS_NIVEL = (("secu", "secundaria"),                 # secundaria, telesecundaria, "secu."
                    *((k, "bachillerato") for k in ("bachiller", "prepa", "media superior",
                                                    "medio superior", "conalep", "cbt", "cetis",
                                                    "cecyt", "cobach")),
                    ("primaria", "primaria"), ("preescolar", "preescolar"),
                    ("kinder", "preescolar"))


def _sin_acentos(texto: str) -> str:
    t = unicodedata.normalize("NFKD", str(texto or "").strip().lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def _normalizar_cct(cct: str) -> str:
    """CCT tal como lo escribió alguien → mayúsculas, sin espacios ni guiones."""
    return re.sub(r"[\s-]+", "", str(cct or "")).upper()


def _nivel_por_cct(cct: str) -> str | None:
    """Nivel educativo leído del propio CCT; None si el formato no es oficial o el subtipo es mixto."""
    cct = _normalizar_cct(cct)
    return TIPOS_CCT.get(cct[3:5]) if _FORMATO_CCT.match(cct) else None


def _texto_simple(texto: str) -> str:
    """Minúsculas, sin acentos, sólo letras/dígitos separados por un espacio."""
    return re.sub(r"[^a-z0-9]+", " ", _sin_acentos(texto)).strip()


def _normalizar_nivel(texto: str) -> str:
    """Nivel declarado ("Secundaria Técnica", "CONALEP"…) → nivel canónico.

    Un nivel no reconocido regresa "" (no se compara): mejor no escalar que escalar en falso."""
    t = _texto_simple(texto)
    for clave, nivel in _SINONIMOS_NIVEL:
        if clave in t:
            return nivel
    return ""


def _comparar_declarado(escuela: dict, cve_mun_declarado: str, nivel_declarado: str,
                        alumnos_declarados: int, internet_declarado: str,
                        nombre_municipio: str = "") -> list[str]:
    """Contradicciones entre lo que declara la escuela y la SEP (un mensaje por cada una).

    Alumnos e internet sólo se comparan si la escuela trae estadística 911 (alumnos > 0): en el
    catálogo SEP 2026 esas columnas vienen en 0, que significa "desconocido", no "sin internet".
    El municipio puede venir como clave (con o sin el cero inicial) o como nombre.
    """
    msgs = []
    cve = str(cve_mun_declarado or "").strip()
    if re.fullmatch(r"\d{4,5}", cve):
        if cve.zfill(5) != escuela["cve_mun"]:
            msgs.append(f"Municipio declarado {cve} ≠ SEP {escuela['cve_mun']}.")
    elif cve and nombre_municipio:
        dicho, sep = _texto_simple(cve), _texto_simple(nombre_municipio)
        if dicho != sep and dicho not in sep and sep not in dicho:
            msgs.append(f"Municipio declarado '{cve}' ≠ SEP {nombre_municipio} ({escuela['cve_mun']}).")
    nivel = _normalizar_nivel(nivel_declarado)
    if nivel and nivel != escuela["nivel"]:
        msgs.append(f"Nivel declarado '{nivel_declarado}' ≠ SEP '{escuela['nivel']}'.")
    sep_alumnos = escuela.get("alumnos") or 0
    if sep_alumnos > 0:
        declarados = int(alumnos_declarados)
        if declarados >= 0 and abs(declarados - sep_alumnos) > TOLERANCIA_ALUMNOS * sep_alumnos:
            msgs.append(f"Alumnos declarados {declarados} ≠ SEP {sep_alumnos}.")
        inet = _sin_acentos(internet_declarado)
        if inet in ("si", "no") and (inet == "si") != bool(escuela.get("tiene_internet")):
            sep_inet = "con internet" if escuela.get("tiene_internet") else "sin internet"
            msgs.append(f"Internet declarado '{internet_declarado}' ≠ SEP ({sep_inet}).")
    return msgs


def _clasificar(escuela: dict, municipio: dict | None, percentil: float | None,
                servicios: list[dict], discrepancias: list[str]) -> dict:
    """Decisión sobre una solicitud de una escuela que SÍ está en el catálogo. Primera regla que aplica:
    1. nivel fuera de secundaria/bachillerato → FUERA_DE_ALCANCE
    2. dato declarado que contradice a la SEP → DISCREPANCIA (escalar a un humano)
    3. municipio sin tasa de fecundidad adolescente → REQUIERE_INFORMACION
    4. ATENDER con prioridad según el percentil nacional de necesidad (alta / media / baja);
       si ya hay servicio de gobierno, baja UN escalón (complementar, no duplicar)
    """
    if escuela["nivel"] not in NIVELES_OBJETIVO:
        return {"veredicto": "FUERA_DE_ALCANCE", "prioridad": None,
                "motivos": [f"Nivel '{escuela['nivel']}': Generación Viva es para secundaria y bachillerato."]}
    if discrepancias:
        return {"veredicto": "DISCREPANCIA", "prioridad": None,
                "motivos": [*discrepancias,
                            "Escalar a un humano: confirmar con la escuela; no usar la cifra declarada."]}
    if not municipio or municipio.get("tef_adolescente") is None:
        return {"veredicto": "REQUIERE_INFORMACION", "prioridad": None,
                "motivos": ["El municipio no tiene tasa de fecundidad adolescente (CONAPO); "
                            "no se puede medir la necesidad."]}
    prioridad = next((p for p, umbral in UMBRALES_PRIORIDAD if percentil is not None and percentil >= umbral),
                     "baja")
    motivos = [f"Necesidad del municipio en el percentil "
               f"{round(percentil, 2) if percentil is not None else 'desconocido'} nacional "
               "(fecundidad adolescente, marginación, escuelas)."]
    if servicios:
        prioridad = _UN_ESCALON_ABAJO[prioridad]
        motivos += [f"Complementar, no duplicar: ya existe {s['tipo']}: {s['nombre']} "
                    f"({s['institucion']}); la prioridad baja un escalón." for s in servicios[:3]]
        if len(servicios) > 3:
            motivos.append(f"… y {len(servicios) - 3} servicios de gobierno más en el municipio.")
    return {"veredicto": "ATENDER", "prioridad": prioridad, "motivos": motivos}



def _percentil_necesidad(cve_mun: str) -> float | None:
    """Percentil NACIONAL (0-1) del puntaje de necesidad del municipio, sin penalización por cobertura.

    El universo son los municipios con escuelas secundaria/bachillerato y tasa de fecundidad. La
    cobertura de gobierno NO se resta aquí: la maneja la regla 4 de _clasificar (no contarla dos
    veces). Es nacional porque el equipo de educadores es uno solo para todo el país.
    """
    filas = consultar(
        f"""SELECT m.cve_mun, m.tef_adolescente, m.grado_marginacion,
                   (SELECT COUNT(*) FROM escuelas e WHERE e.cve_mun = m.cve_mun
                      AND e.nivel IN ({",".join("?" * len(NIVELES_OBJETIVO))})) AS n_escuelas
            FROM municipios m WHERE m.tef_adolescente IS NOT NULL""",
        NIVELES_OBJETIVO, base="publicos")
    filas = [{**f, "cobertura_gobierno": False} for f in filas if f["n_escuelas"] > 0]
    propio = next((f for f in _puntajes(filas) if f["cve_mun"] == cve_mun), None)
    if propio is None:
        return None
    if len(filas) == 1:
        return 1.0
    menores = sum(1 for f in filas if f["puntaje_prioridad"] < propio["puntaje_prioridad"])
    return menores / (len(filas) - 1)     # sin redondear: se compara con los umbrales


_SIGUIENTE_PASO = {
    "ATENDER": "ficha_para_experto(cve_mun, cct)",
    "DISCREPANCIA": "Escalar a un humano antes de proponer",
    "REQUIERE_INFORMACION": "Pedir a la escuela el dato faltante",
    "FUERA_DE_ALCANCE": "Responder que Generación Viva es para secundaria y bachillerato",
}


def evaluar_solicitud(cct: str, cve_mun_declarado: str = "", nivel_declarado: str = "",
                      alumnos_declarados: int = -1, internet_declarado: str = "") -> dict:
    """Decide si conviene atender la solicitud de una escuela (jornada o taller de Generación Viva).

    Úsala siempre que una escuela pida una jornada o taller. La decisión la calcula el código, no la
    cambies. Reglas, en orden (aplica la primera):
      - Escuela de primaria, preescolar u otro nivel → FUERA_DE_ALCANCE.
      - CCT que no está en el catálogo SEP cargado o con formato inválido → REQUIERE_INFORMACION.
      - Lo que declara la escuela (municipio, nivel, alumnos, internet) contradice a la SEP →
        DISCREPANCIA: escalar a un humano, no usar la cifra declarada.
      - Municipio sin tasa de fecundidad adolescente → REQUIERE_INFORMACION.
      - Si no, ATENDER con prioridad alta / media / baja según el percentil nacional de necesidad;
        si ya hay Centro Amigable o programa de gobierno, la prioridad baja un escalón
        (complementar, no duplicar).

    Args:
        cct: Clave de centro de trabajo SEP de la escuela, p. ej. "07DES0001A".
        cve_mun_declarado: Clave INEGI de 5 dígitos que dice la escuela ("" si no la dijo).
        nivel_declarado: Nivel que dice la escuela ("secundaria", "prepa"…; "" si no lo dijo).
        alumnos_declarados: Alumnos que dice tener (-1 si no lo dijo).
        internet_declarado: "si" / "no" si dice tener internet ("" si no lo dijo).

    Returns:
        dict con veredicto (ATENDER | DISCREPANCIA | REQUIERE_INFORMACION | FUERA_DE_ALCANCE),
        prioridad (alta/media/baja o None), motivos, escuela, municipio, percentil_necesidad,
        cobertura_gobierno, datos_911 (False = alumnos/internet no verificables) y siguiente_paso.
    """
    clave = _normalizar_cct(cct)
    if not clave:
        return {"status": "error", "mensaje": "Falta el CCT de la escuela."}
    base = {"status": "ok", "cct": clave, "escuela": None, "municipio": None,
            "percentil_necesidad": None, "cobertura_gobierno": [], "datos_911": False,
            "fuentes": "SEP (catálogo de escuelas), CONAPO 2023 (fecundidad), CONAPO (marginación), "
                      "Directorio de Centros Amigables (gobierno)"}
    esc = consultar("""SELECT cct, nombre, nivel, sostenimiento, cve_mun, localidad, alumnos,
                              tiene_internet FROM escuelas WHERE cct = ?""", (clave,), base="publicos")
    if not esc:
        nivel = _nivel_por_cct(clave)
        if nivel and nivel not in NIVELES_OBJETIVO:
            dec = {"veredicto": "FUERA_DE_ALCANCE", "prioridad": None,
                   "motivos": [f"El CCT corresponde a {nivel}: Generación Viva es para secundaria y "
                               "bachillerato."]}
        elif _FORMATO_CCT.match(clave):
            dec = {"veredicto": "REQUIERE_INFORMACION", "prioridad": None,
                   "motivos": ["La escuela no está en el catálogo SEP cargado (municipio nuevo o sin "
                               "clave 2020); pedir a la escuela su municipio."]}
        else:
            dec = {"veredicto": "REQUIERE_INFORMACION", "prioridad": None,
                   "motivos": ["Formato de CCT inválido; pedir a la escuela su clave correcta."]}
        return {**base, **dec, "siguiente_paso": _SIGUIENTE_PASO[dec["veredicto"]]}

    escuela = esc[0]
    mun = consultar("""SELECT cve_mun, municipio, estado, tef_adolescente, grado_marginacion
                       FROM municipios WHERE cve_mun = ?""", (escuela["cve_mun"],), base="publicos")
    municipio = mun[0] if mun else None
    servicios = _servicios(escuela["cve_mun"])
    percentil = _percentil_necesidad(escuela["cve_mun"])
    discrepancias = _comparar_declarado(escuela, cve_mun_declarado, nivel_declarado,
                                        alumnos_declarados, internet_declarado,
                                        municipio["municipio"] if municipio else "")
    dec = _clasificar(escuela, municipio, percentil, servicios, discrepancias)
    datos_911 = (escuela["alumnos"] or 0) > 0
    if not datos_911:
        dec["motivos"].append("Alumnos/internet no verificables (catálogo SEP sin estadística 911).")
    return {**base, **dec, "escuela": _vista_escuela(escuela), "municipio": municipio,
            "percentil_necesidad": round(percentil, 2) if percentil is not None else None,
            "cobertura_gobierno": servicios,
            "datos_911": datos_911, "siguiente_paso": _SIGUIENTE_PASO[dec["veredicto"]]}


ORDEN_VEREDICTO = {"ATENDER": 0, "DISCREPANCIA": 1, "REQUIERE_INFORMACION": 2, "FUERA_DE_ALCANCE": 3}
ORDEN_PRIORIDAD = {"alta": 0, "media": 1, "baja": 2, None: 3}
MAX_SOLICITUDES = 10


def priorizar_solicitudes(ccts: str) -> dict:
    """Ordena una cola de solicitudes de escuelas (de la más a la menos conveniente de atender).

    Evalúa cada CCT con las mismas reglas de evaluar_solicitud y ordena: primero ATENDER (alta, media,
    baja; en empate va primero la escuela SIN cobertura de gobierno y luego la de mayor necesidad),
    después DISCREPANCIA, REQUIERE_INFORMACION y FUERA_DE_ALCANCE. NO asigna cupo de educadores:
    ordena la cola y la decisión final es humana.

    Args:
        ccts: CCTs separados por coma, punto y coma o salto de línea, p. ej. "07DES0001A, 20DTV0123K"
            (máximo 10; se quitan repetidos).

    Returns:
        dict con 'solicitudes' ordenadas (cct, veredicto, prioridad, cve_mun, municipio,
        percentil_necesidad, cobertura, motivos), 'resumen' (conteo por veredicto) y 'omitidas'.
    """
    partes = re.split(r"[,;\n]+", str(ccts or ""))
    claves = list(dict.fromkeys(c for c in (_normalizar_cct(x) for x in partes) if c))
    if not claves:
        return {"status": "error", "mensaje": "Da al menos un CCT (separados por coma)."}
    claves, omitidas = claves[:MAX_SOLICITUDES], claves[MAX_SOLICITUDES:]
    filas = []
    for clave in claves:
        r = evaluar_solicitud(clave)
        mun = r["municipio"] or {}
        filas.append({"cct": r["cct"], "veredicto": r["veredicto"], "prioridad": r["prioridad"],
                      "cve_mun": mun.get("cve_mun"), "municipio": mun.get("municipio"),
                      "percentil_necesidad": r["percentil_necesidad"],
                      "cobertura": bool(r["cobertura_gobierno"]), "motivos": r["motivos"]})
    filas.sort(key=lambda f: (ORDEN_VEREDICTO[f["veredicto"]], ORDEN_PRIORIDAD[f["prioridad"]],
                              f["cobertura"], -(f["percentil_necesidad"] or 0)))
    resumen: dict[str, int] = {}
    for f in filas:
        resumen[f["veredicto"]] = resumen.get(f["veredicto"], 0) + 1
    return {"status": "ok", "solicitudes": filas, "resumen": resumen, "omitidas": omitidas}
