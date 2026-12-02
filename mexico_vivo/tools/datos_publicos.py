"""Herramientas del EVALUADOR (dueño: Meyer) sobre datos públicos.

Fuente: datos/publicos.db, construida por scripts/preparar_datos_publicos.py a partir de
  - CONAPO: tasa específica de fecundidad adolescente por municipio 2023
  - CONAPO: índice de marginación municipal
  - SEP: catálogo de centros de trabajo (escuelas, con internet/computadoras)
  - Directorio de Centros Amigables (tabla servicios_gobierno; el PDF completo va por RAG)

Estas funciones se registran en servidor_mcp.py y el Evaluador las consume por MCP.
Reglas: herramientas específicas (no SQL libre), regresar poco (top N, columnas útiles).
"""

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
    """Escuelas de un municipio con sus características (para decidir programa y canal de contacto).

    Args:
        cve_mun: Clave INEGI de 5 dígitos.
        nivel: "secundaria", "bachillerato" o "" para todos.
        limite: Máximo de escuelas a regresar (máximo 30).

    Returns:
        dict con 'escuelas': cct, nombre, nivel, sostenimiento, alumnos, tiene_internet,
        tiene_computadoras, email, telefono.
    """
    limite = max(1, min(int(limite), 30))
    filas = consultar(
        """SELECT cct, nombre, nivel, sostenimiento, localidad, alumnos,
                  tiene_internet, tiene_computadoras, email, telefono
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
        (cve_mun, *NIVELES_OBJETIVO), base="publicos")
    return r[0]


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


def ficha_para_experto(cve_mun: str) -> dict:
    """Resumen de un municipio en el formato EXACTO que necesita el Experto para auditar.

    Úsala para cada candidato final: regresa los argumentos de audit_proposal (n_escuelas,
    n_alumnos, escuelas_con_internet, programas_gobierno) para que el Experto no tenga que adivinar.

    Args:
        cve_mun: Clave INEGI de 5 dígitos.

    Returns:
        dict con cve_mun, municipio, estado, tef_adolescente, grado_marginacion, n_escuelas,
        n_alumnos, escuelas_con_internet, programas_gobierno (texto) y escuelas_objetivo (cct).
    """
    m = consultar("SELECT * FROM municipios WHERE cve_mun = ?", (cve_mun,), base="publicos")
    if not m:
        return {"status": "error", "mensaje": f"No existe el municipio {cve_mun!r}."}
    m = m[0]
    srv = _servicios(cve_mun)
    escuelas = consultar(
        f"""SELECT cct, nombre, nivel, alumnos, tiene_internet FROM escuelas
            WHERE cve_mun = ? AND nivel IN ({",".join("?" * len(NIVELES_OBJETIVO))})
            ORDER BY alumnos DESC LIMIT 10""", (cve_mun, *NIVELES_OBJETIVO), base="publicos")
    return {"status": "ok", "cve_mun": cve_mun, "municipio": m["municipio"], "estado": m["estado"],
            "tef_adolescente": m["tef_adolescente"], "nivel_tefa": m.get("nivel_tefa"),
            "region": m.get("region"), "grado_marginacion": m["grado_marginacion"],
            **_resumen_escuelas(cve_mun),
            "programas_gobierno": "; ".join(f"{s['tipo']}: {s['nombre']} ({s['institucion']})"
                                            for s in srv),
            "escuelas_objetivo": escuelas,
            "fuentes": "CONAPO 2023 (fecundidad), CONAPO (marginación), SEP (escuelas), "
                       "Directorio de Centros Amigables (gobierno)"}
