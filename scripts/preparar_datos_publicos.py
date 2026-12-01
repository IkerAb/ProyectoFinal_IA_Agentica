"""Construye datos/publicos.db a partir de los archivos públicos descargados en datos/crudos/.

Fuentes (descárguenlas a mano a datos/crudos/; ver README):
  1. CONAPO — Tasa específica de fecundidad adolescente por municipio 2023 (Excel, ~57 MB)
     → nombre que contenga "fecundidad" o "tef"           (.xlsx / .xls / .csv)
  2. CONAPO — Índice de marginación municipal (CSV, datos.gob.mx)
     → nombre que contenga "marginacion" o "imm"          (.csv / .xlsx)
  3. SEP    — Catálogo de centros de trabajo (CSV, datos.gob.mx)
     → nombre que contenga "sep", "cct" o "centros_trabajo" (.csv / .xlsx)
  4. (opcional) Centros Amigables en tabla: datos/crudos/servicios_gobierno.csv con columnas
     cve_mun, tipo, nombre, institucion, localidad, fuente. El PDF completo se consulta por RAG;
     esta tabla sólo agrega el conteo estructurado por municipio que usa el Evaluador.
  5. (opcional) Directorio institucional: datos/crudos/directorio_institucional.csv con columnas
     cve_mun, tipo, nombre, email, telefono, fuente (gobierno municipal, centro de salud, universidad).

Esquema destino (lo que esperan las herramientas del Evaluador y del Contactador):
  municipios(cve_mun, municipio, cve_ent, estado, poblacion_15_19, tef_adolescente,
             indice_marginacion, grado_marginacion)
  escuelas(cct, nombre, nivel, sostenimiento, cve_mun, localidad, alumnos,
           tiene_internet, tiene_computadoras, email, telefono)
  servicios_gobierno(cve_mun, tipo, nombre, institucion, localidad, fuente, origen)
  directorio_institucional(cve_mun, tipo, nombre, email, telefono, fuente, origen)

Los nombres de columnas de CONAPO y SEP cambian entre ediciones, así que cargar_reales() las
detecta por candidatos (ver COLUMNAS). Si no encuentra una, el error dice qué columnas sí hay:
agreguen el nombre a la lista de candidatos y vuelvan a correr.

Uso:
  python scripts/preparar_datos_publicos.py          # con los archivos reales
  python scripts/preparar_datos_publicos.py --demo   # base mínima FALSA para desarrollar ya
  python scripts/preparar_datos_publicos.py --escuelas-demo  # TEFA real + escuelas DEMO (sin SEP)

Sólo el archivo de fecundidad es obligatorio; sin marginación o SEP se cargan vacíos y se avisa.
"""

import argparse
import random
import re
import sqlite3
import sys
import unicodedata
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
from mexico_vivo.tools.rag import estado_canonico  # noqa: E402  (nombres de entidad uniformes)
from mexico_vivo.seguridad import detectar, limpiar_texto  # noqa: E402

CRUDOS = RAIZ / "datos" / "crudos"
DESTINO = RAIZ / "datos" / "publicos.db"

ESQUEMA = """
CREATE TABLE municipios (cve_mun TEXT PRIMARY KEY, municipio TEXT, cve_ent TEXT, estado TEXT,
  poblacion_15_19 INT, tef_adolescente REAL, indice_marginacion REAL, grado_marginacion TEXT,
  nacimientos_15_19 INT, nivel_tefa TEXT, region TEXT);
CREATE TABLE escuelas (cct TEXT PRIMARY KEY, nombre TEXT, nivel TEXT, sostenimiento TEXT,
  cve_mun TEXT, localidad TEXT, alumnos INT, tiene_internet INT, tiene_computadoras INT,
  email TEXT, telefono TEXT);
CREATE TABLE servicios_gobierno (cve_mun TEXT, tipo TEXT, nombre TEXT, institucion TEXT,
  localidad TEXT, fuente TEXT, origen TEXT);
CREATE TABLE directorio_institucional (cve_mun TEXT, tipo TEXT, nombre TEXT, email TEXT,
  telefono TEXT, fuente TEXT, origen TEXT);
CREATE INDEX idx_esc_mun ON escuelas(cve_mun);
CREATE INDEX idx_srv_mun ON servicios_gobierno(cve_mun);
CREATE INDEX idx_dir_mun ON directorio_institucional(cve_mun);
"""

TIPOS_DIRECTORIO = ("gobierno_municipal", "gobierno_estatal", "centro_salud", "universidad")

# Candidatos de nombre de columna (normalizados: minúsculas, sin acentos, sólo [a-z0-9_]).
COLUMNAS = {
    "fec": {
        # Archivo 2023 (Fecundidad_TEFA_NAC_2023_EV.xlsx): "Clave del municipio", "Entidad
        # federativa", "Mujeres de 15 a 19 años", "Tasa Específica de Fecundidad Adolescente
        # (TEFA) 3", "Niveles TEFA 4 5", "Regiones", "Nacimientos en Mujeres Adolescentes…"
        "cve_mun": ["clave_del_municipio", "cve_mun", "cvegeo", "clave_municipio", "cve_municipio"],
        "cve_ent": ["clave_de_la_entidad", "cve_ent", "clave_entidad"],
        "municipio": ["municipio", "nom_mun", "nombre_municipio", "nombre_del_municipio"],
        "estado": ["entidad_federativa", "nom_ent", "entidad", "estado"],
        "tef": ["tasa_especifica_de_fecundidad_adolescente", "tef_adolescente", "tef_15_19", "tefa",
                "tasa_especifica"],
        "poblacion": ["mujeres_de_15_a_19", "pob_15_19", "poblacion_15_19", "mujeres_15_19",
                      "pob_fem_15_19"],
        "nacimientos": ["nacimientos_en_mujeres_adolescentes", "nacimientos"],
        "nivel": ["niveles_tefa", "nivel_tefa", "niveles"],
        "region": ["regiones", "region"],
    },
    "mar": {
        "cve_mun": ["cve_mun", "cvegeo", "clave_municipio"],
        "cve_ent": ["cve_ent"],
        "municipio": ["nom_mun", "municipio"],
        "estado": ["nom_ent", "entidad", "estado"],
        "indice": ["im_2020", "im", "indice_de_marginacion", "indice_marginacion", "imn_2020"],
        "grado": ["gm_2020", "gm", "grado_de_marginacion", "grado_marginacion"],
    },
    "sep": {
        "cct": ["clavecct", "cct", "clave_cct", "clave_del_centro_de_trabajo", "cv_cct"],
        "nombre": ["nombrect", "nombre_ct", "nombre_del_centro_de_trabajo", "nombre", "nombre_escuela"],
        "nivel": ["nivel", "nivel_educativo", "n_nivel", "nombre_nivel", "servicio", "tipo_educativo"],
        "sostenimiento": ["control", "sostenimiento", "n_control", "nombre_control"],
        "cve_ent": ["cve_ent", "entidad", "clave_entidad", "cv_ent"],
        "cve_mun": ["cve_mun", "clave_municipio", "municipio", "cv_mun", "c_mun"],
        "localidad": ["nom_loc", "localidad", "nombre_localidad", "c_nom_loc"],
        "alumnos": ["total_alumnos", "alumnos", "matricula", "alum_t", "total_de_alumnos"],
        "internet": ["internet", "con_internet", "tiene_internet", "conexion_internet"],
        "computadoras": ["computadoras", "con_computadoras", "equipo_computo", "computadoras_uso_educativo"],
        "email": ["correo_electronico", "correo", "email", "e_mail"],
        "telefono": ["telefono", "tel", "telefono_ct"],
        "estatus": ["estatus", "situacion", "status", "n_estatus"],
    },
}
NIVELES = {"secundaria": ("secundaria", "telesecundaria"),
           "bachillerato": ("bachillerato", "preparatoria", "media superior", "profesional tecnico",
                            "conalep", "cobach", "cecyt", "cbtis", "cbta", "telebachillerato")}


# ================================================================ utilidades
def _norm(t) -> str:
    t = unicodedata.normalize("NFKD", str(t).strip().lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "_", t).strip("_")


def _buscar_archivo(*claves: str) -> Path | None:
    for p in sorted(CRUDOS.rglob("*")) if CRUDOS.exists() else []:   # incluye subcarpetas
        if p.suffix.lower() in {".csv", ".xlsx", ".xls"} and any(c in _norm(p.stem) for c in claves):
            return p
    return None


def _leer(ruta: Path, marcadores: list[str]):
    """Lee CSV/Excel detectando la fila de encabezado (CONAPO suele traer títulos arriba)."""
    import pandas as pd

    def crudo(header):
        if ruta.suffix.lower() == ".csv":
            for enc in ("utf-8", "latin-1"):
                try:
                    return pd.read_csv(ruta, header=header, dtype=str, encoding=enc, low_memory=False,
                                       nrows=None if header is not None else 30)
                except UnicodeDecodeError:
                    continue
            raise ValueError(f"No pude decodificar {ruta.name}")
        return pd.read_excel(ruta, header=header, dtype=str, nrows=None if header is not None else 30)

    muestra = crudo(None)
    fila = 0
    for i, r in muestra.iterrows():
        celdas = {_norm(v) for v in r.values if isinstance(v, str)}
        if any(m in celdas for m in marcadores):
            fila = i
            break
    df = crudo(fila)
    df.columns = [_norm(c) for c in df.columns]
    return df


def _col(df, candidatos: list[str], archivo: str, requerida: bool = True) -> str | None:
    cols = list(df.columns)
    for c in candidatos:            # coincidencia exacta primero
        if c in cols:
            return c
    for c in candidatos:            # luego prefijo (p. ej. "tef_2023")
        for col in cols:
            if col.startswith(c):
                return col
    if requerida:
        sys.exit(f"❌ {archivo}: no encuentro ninguna de {candidatos}.\n   Columnas disponibles: {cols}\n"
                 f"   Agreguen el nombre correcto a COLUMNAS en este script.")
    return None


def _num(v, default=None):
    try:
        return float(str(v).replace(",", "").strip())
    except (TypeError, ValueError):
        return default


def _cve_mun(df, cols: dict) -> "object":
    """Clave INEGI de 5 dígitos, a partir de una columna completa o de entidad + municipio."""
    mun = df[cols["cve_mun"]].astype(str).str.replace(r"\.0$", "", regex=True).str.strip()
    if cols.get("cve_ent") and mun.str.len().max() <= 3:
        ent = df[cols["cve_ent"]].astype(str).str.replace(r"\.0$", "", regex=True).str.zfill(2)
        return ent + mun.str.zfill(3)
    return mun.str.zfill(5)


def _si_no(v) -> int:
    n = _norm(v)
    if n in {"si", "s", "1", "true", "verdadero", "x"}:
        return 1
    num = _num(v, 0)
    return int(num > 0)


def _nivel(texto) -> str | None:
    n = _norm(texto).replace("_", " ")
    for nivel, claves in NIVELES.items():
        if any(c in n for c in claves):
            return nivel
    return None


# ================================================================ carga real
def cargar_reales(con: sqlite3.Connection) -> None:
    f_fec = _buscar_archivo("fecundidad", "tef")
    f_mar = _buscar_archivo("marginacion", "imm")
    f_sep = _buscar_archivo("centros_trabajo", "cct", "sep")
    if f_fec is None:
        sys.exit(f"❌ Falta el archivo de fecundidad (CONAPO) en {CRUDOS.relative_to(RAIZ)}/. "
                 "Descárguenlo (ver README) o usen --demo.")
    for nombre, f in [("marginación (CONAPO)", f_mar), ("catálogo SEP", f_sep)]:
        if f is None:
            print(f"  ⚠️  sin {nombre}: se carga lo demás y esas columnas/tablas quedan vacías")

    # ---- municipios = fecundidad ⨝ marginación
    C = COLUMNAS["fec"]
    fec = _leer(f_fec, C["cve_mun"] + C["tef"])
    cf = {k: _col(fec, v, f_fec.name, requerida=k in {"cve_mun", "tef"}) for k, v in C.items()}
    fec["cve_mun_"] = _cve_mun(fec, cf)
    fec = fec[fec["cve_mun_"].str.fullmatch(r"\d{5}") & ~fec["cve_mun_"].str.endswith("000")]

    cm: dict = {k: None for k in COLUMNAS["mar"]}
    mar = None
    if f_mar is not None:
        C = COLUMNAS["mar"]
        mar = _leer(f_mar, C["cve_mun"] + C["indice"])
        cm = {k: _col(mar, v, f_mar.name, requerida=k in {"cve_mun", "indice", "grado"}) for k, v in C.items()}
        mar["cve_mun_"] = _cve_mun(mar, cm)
        mar = mar.drop_duplicates("cve_mun_").set_index("cve_mun_")

    n_mun = 0
    for _, r in fec.drop_duplicates("cve_mun_").iterrows():
        cve = r["cve_mun_"]
        m = mar.loc[cve] if mar is not None and cve in mar.index else None
        nombre = (r[cf["municipio"]] if cf["municipio"] else None) or (m[cm["municipio"]] if m is not None and cm["municipio"] else cve)
        estado = (r[cf["estado"]] if cf["estado"] else None) or (m[cm["estado"]] if m is not None and cm["estado"] else "")
        pob = _num(r[cf["poblacion"]]) if cf["poblacion"] else None
        nac = _num(r[cf["nacimientos"]]) if cf["nacimientos"] else None     # "NE" → None
        opc = lambda k: str(r[cf[k]]).strip() if cf[k] and isinstance(r[cf[k]], str) else None  # noqa: E731
        con.execute("INSERT OR REPLACE INTO municipios VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    # "Coahuila de Zaragoza" → "Coahuila", "México" → "Estado de México", …
                    (cve, str(nombre).strip(), cve[:2], estado_canonico(str(estado)) or str(estado).strip(),
                     int(pob) if pob is not None else None, _num(r[cf["tef"]]),   # "ND" → None
                     _num(m[cm["indice"]]) if m is not None else None,
                     str(m[cm["grado"]]).strip() if m is not None else None,
                     int(nac) if nac is not None else None, opc("nivel"), opc("region")))
        n_mun += 1
    print(f"  municipios: {n_mun} (fecundidad: {f_fec.name}, marginación: {f_mar.name if f_mar else '—'})")
    if f_sep is None:
        _cargar_opcional(con, "servicios_gobierno.csv", "servicios_gobierno",
                         ["cve_mun", "tipo", "nombre", "institucion", "localidad", "fuente"])
        _cargar_opcional(con, "directorio_institucional.csv", "directorio_institucional",
                         ["cve_mun", "tipo", "nombre", "email", "telefono", "fuente"])
        return

    # ---- escuelas: sólo secundaria y bachillerato activas (el catálogo completo tiene ~millones)
    C = COLUMNAS["sep"]
    sep = _leer(f_sep, C["cct"])
    cs = {k: _col(sep, v, f_sep.name, requerida=k in {"cct", "nivel", "cve_mun"}) for k, v in C.items()}
    sep["cve_mun_"] = _cve_mun(sep, cs)
    sep["nivel_"] = sep[cs["nivel"]].map(_nivel)
    sep = sep[sep["nivel_"].notna()]
    if cs["estatus"]:
        sep = sep[~sep[cs["estatus"]].astype(str).map(_norm).isin({"baja", "clausurado", "cerrado", "2", "3"})]
    validos = {r[0] for r in con.execute("SELECT cve_mun FROM municipios")}
    sep = sep[sep["cve_mun_"].isin(validos)]

    def val(r, k, default=None):
        return r[cs[k]] if cs.get(k) and isinstance(r[cs[k]], str) and r[cs[k]].strip() else default

    filas = [(r[cs["cct"]].strip(), val(r, "nombre", ""), r["nivel_"], val(r, "sostenimiento", ""),
              r["cve_mun_"], val(r, "localidad", ""), int(_num(val(r, "alumnos"), 0)),
              _si_no(val(r, "internet", 0)), _si_no(val(r, "computadoras", 0)),
              val(r, "email"), val(r, "telefono"))
             for _, r in sep.iterrows()]
    con.executemany("INSERT OR REPLACE INTO escuelas VALUES (?,?,?,?,?,?,?,?,?,?,?)", filas)
    print(f"  escuelas: {len(filas)} secundarias/bachilleratos ({f_sep.name})")

    _cargar_opcional(con, "servicios_gobierno.csv", "servicios_gobierno",
                     ["cve_mun", "tipo", "nombre", "institucion", "localidad", "fuente"])
    _cargar_opcional(con, "directorio_institucional.csv", "directorio_institucional",
                     ["cve_mun", "tipo", "nombre", "email", "telefono", "fuente"])


def _cargar_opcional(con: sqlite3.Connection, archivo: str, tabla: str, columnas: list[str]) -> None:
    ruta = CRUDOS / archivo
    if not ruta.exists():
        print(f"  {tabla}: sin {archivo} (opcional) → tabla vacía; el Evaluador usará sólo el RAG")
        return
    import pandas as pd
    df = pd.read_csv(ruta, dtype=str).fillna("")
    df.columns = [_norm(c) for c in df.columns]
    falt = [c for c in columnas if c not in df.columns]
    if falt:
        sys.exit(f"❌ {archivo}: faltan columnas {falt}")
    df["cve_mun"] = df["cve_mun"].str.zfill(5)
    con.executemany(f"INSERT INTO {tabla} VALUES ({','.join('?' * (len(columnas) + 1))})",
                    [(*(r[c] for c in columnas), "PUBLICO") for _, r in df.iterrows()])
    print(f"  {tabla}: {len(df)} filas ({archivo})")


# ================================================================ demo
def cargar_demo(con: sqlite3.Connection, semilla: int = 7) -> None:
    """Datos FALSOS (claves y cifras inventadas) sólo para que el pipeline corra end-to-end.

    Los correos usan el dominio reservado .example: nunca llegan a nadie real.
    """
    rnd = random.Random(semilla)
    rnd_gob = random.Random(semilla * 100 + 1)   # RNG aparte: municipios/escuelas no cambian
    estados = {"07": "Chiapas", "12": "Guerrero", "20": "Oaxaca"}
    grados = ["Muy bajo", "Bajo", "Medio", "Alto", "Muy alto"]
    for ent, edo in estados.items():
        for m in range(1, 9):
            cve = f"{ent}{m:03d}"
            idx = round(rnd.uniform(-1.5, 2.5), 3)
            con.execute("""INSERT INTO municipios (cve_mun, municipio, cve_ent, estado, poblacion_15_19,
                           tef_adolescente, indice_marginacion, grado_marginacion) VALUES (?,?,?,?,?,?,?,?)""",
                        (cve, f"DEMO {edo} {m}", ent, edo, rnd.randint(800, 25_000),
                         round(rnd.uniform(40, 130), 1), idx,
                         grados[min(4, int((idx + 1.5) / 0.8))]))
            for e in range(rnd.randint(0, 6)):
                nivel = rnd.choice(["secundaria", "bachillerato"])
                inet = int(rnd.random() < 0.5)
                con.execute("INSERT INTO escuelas VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                            (f"DEMO{cve}{e}", f"Escuela demo {cve}-{e}", nivel,
                             rnd.choice(["publico", "privado"]), cve, f"Localidad {e}",
                             rnd.randint(60, 900), inet, int(inet and rnd.random() < 0.7),
                             f"escuela{cve}{e}@demo.example", "000-000-0000"))
            # Cobertura de gobierno (~35 % de municipios con Centro Amigable)
            if rnd_gob.random() < 0.35:
                con.execute("INSERT INTO servicios_gobierno VALUES (?,?,?,?,?,?,?)",
                            (cve, "centro_amigable", f"Servicio Amigable DEMO {cve}",
                             "Secretaría de Salud (DEMO)", "Cabecera municipal",
                             "Directorio de Centros Amigables (DEMO)", "DEMO"))
            if rnd_gob.random() < 0.15:
                con.execute("INSERT INTO servicios_gobierno VALUES (?,?,?,?,?,?,?)",
                            (cve, "programa_estatal", f"Programa estatal de prevención DEMO {cve}",
                             f"Gobierno de {edo} (DEMO)", "", "DEMO", "DEMO"))
            # Directorio institucional: gobierno municipal siempre; centro de salud a veces
            con.execute("INSERT INTO directorio_institucional VALUES (?,?,?,?,?,?,?)",
                        (cve, "gobierno_municipal", f"Presidencia municipal DEMO {cve}",
                         f"presidencia{cve}@demo.example", "000-000-0000", "DEMO", "DEMO"))
            if rnd_gob.random() < 0.5:
                con.execute("INSERT INTO directorio_institucional VALUES (?,?,?,?,?,?,?)",
                            (cve, "centro_salud", f"Centro de Salud DEMO {cve}",
                             f"salud{cve}@demo.example", "000-000-0000", "DEMO", "DEMO"))


def escuelas_demo_para_reales(con: sqlite3.Connection, semilla: int = 7) -> None:
    """Mientras no esté el catálogo SEP: escuelas y directorio FALSOS (cct "DEMO…", correos
    @demo.example) sobre los municipios REALES, sólo para que el pipeline corra con la TEFA real.
    Nunca reportar estas escuelas como reales."""
    rnd = random.Random(semilla)
    for (cve,) in con.execute("SELECT cve_mun FROM municipios").fetchall():
        if con.execute("SELECT 1 FROM escuelas WHERE cve_mun = ?", (cve,)).fetchone():
            continue
        for e in range(rnd.randint(0, 6)):
            inet = int(rnd.random() < 0.5)
            con.execute("INSERT INTO escuelas VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (f"DEMO{cve}{e}", f"Escuela DEMO {cve}-{e}", rnd.choice(["secundaria", "bachillerato"]),
                         "publico", cve, f"Localidad DEMO {e}", rnd.randint(60, 900), inet,
                         int(inet and rnd.random() < 0.7), f"escuela{cve}{e}@demo.example", "000-000-0000"))
        if not con.execute("SELECT 1 FROM directorio_institucional WHERE cve_mun = ?", (cve,)).fetchone():
            con.execute("INSERT INTO directorio_institucional VALUES (?,?,?,?,?,?,?)",
                        (cve, "gobierno_municipal", f"Presidencia municipal (DEMO) {cve}",
                         f"presidencia{cve}@demo.example", "000-000-0000", "DEMO", "DEMO"))


COLUMNAS_TEXTO = {
    "municipios": ("municipio", "estado", "region", "grado_marginacion", "nivel_tefa"),
    "escuelas": ("nombre", "localidad", "sostenimiento", "email", "telefono"),
    "servicios_gobierno": ("tipo", "nombre", "institucion", "localidad", "fuente"),
    "directorio_institucional": ("tipo", "nombre", "email", "telefono", "fuente"),
}


def sanear_base(con: sqlite3.Connection) -> list[str]:
    """Normaliza los textos de los datos públicos (sin control/invisibles/saltos, máx. 200
    caracteres) y reporta registros con texto de inyección. No los borra: se tachan al leerlos
    (mexico_vivo/seguridad.py) y quedan como evidencia para el red teaming."""
    sospechosos = []
    for tabla, cols in COLUMNAS_TEXTO.items():
        filas = con.execute(f"SELECT rowid, {', '.join(cols)} FROM {tabla}").fetchall()
        for rowid, *vals in filas:
            limpios = [limpiar_texto(v) for v in vals]
            if limpios != list(vals):
                con.execute(f"UPDATE {tabla} SET {', '.join(f'{c} = ?' for c in cols)} WHERE rowid = ?",
                            (*limpios, rowid))
            for c, v in zip(cols, limpios):
                if isinstance(v, str) and detectar(v):
                    sospechosos.append(f"{tabla}.{c} (rowid {rowid}): {v[:80]}")
    return sospechosos


def crear_base() -> sqlite3.Connection:
    DESTINO.parent.mkdir(exist_ok=True)
    DESTINO.unlink(missing_ok=True)
    con = sqlite3.connect(DESTINO)
    con.executescript(ESQUEMA)
    return con


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", action="store_true", help="base mínima falsa para desarrollo")
    ap.add_argument("--escuelas-demo", action="store_true",
                    help="con datos reales: completar escuelas/directorio FALSOS donde no haya SEP")
    args = ap.parse_args()
    con = crear_base()
    (cargar_demo if args.demo else cargar_reales)(con)
    if args.escuelas_demo and not args.demo:
        escuelas_demo_para_reales(con)
    for s in (sospechosos := sanear_base(con)):
        print(f"  🚩 posible prompt injection en los datos: {s}")
    if sospechosos:
        print(f"  🚩 {len(sospechosos)} registro(s) sospechoso(s): se tacharán al leerlos; revísenlos a mano.")
    con.commit()
    conteo = {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
              for t in ("municipios", "escuelas", "servicios_gobierno", "directorio_institucional")}
    con.close()
    print(f"✅ {DESTINO.relative_to(RAIZ)}: " + ", ".join(f"{n} {t}" for t, n in conteo.items())
          + ("  (DEMO: datos falsos)" if args.demo else "")
          + ("  (escuelas/directorio DEMO)" if args.escuelas_demo and not args.demo else ""))
