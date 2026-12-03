"""Extrae el Directorio de Servicios Amigables 2023 (PDF) al CSV que lee preparar_datos_publicos.py.

El PDF (Secretaría de Salud, 172 páginas) trae una tabla por página (de la 4 a la 172) con las
columnas MUNICIPIO, NOMBRE DE LA UNIDAD, DIRECCIÓN, COLONIA, CÓDIGO POSTAL, TELÉFONO, RESPONSABLE,
CORREO, HORARIO y DÍAS. NO trae el estado ni la clave de municipio:
  - El estado sale del índice (página 3): rangos de páginas impresas por estado. La página impresa
    va desfasada 3 respecto a la del PDF; el script verifica que el encabezado de cada estado
    aparezca en su página inicial.
  - La clave INEGI de 5 dígitos se asigna empatando (estado, municipio) contra el índice de
    marginación de CONAPO 2020. Orden: empate exacto → alias escritos a mano (erratas del PDF) →
    sufijos de distrito de Oaxaca → difflib dentro del mismo estado (cutoff 0.88). Cada empate por
    alias o difflib se imprime en stderr (pdf → imm) para auditarlo. Si la llave del IMM está
    repetida dentro de un estado, la fila va a sin_empate (no se adivina).

Entrada:  datos/documentos/centros_amigables/Directorio_Servicios_Amigables_2023.pdf
          datos/crudos/conapo_marginacion/IMM_2020.csv   (claves y nombres de municipio)
Salida:   datos/crudos/servicios_gobierno.csv             (cve_mun,tipo,nombre,institucion,localidad,fuente)
          datos/crudos/servicios_gobierno_sin_empate.csv  (filas sin municipio asignado + motivo)

Uso:
  python scripts/2026-12-02-extraer_centros_amigables.py
  python scripts/preparar_datos_publicos.py
"""

import csv
import difflib
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

import pymupdf

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
from mexico_vivo.tools.rag import estado_canonico  # noqa: E402

CRUDOS = RAIZ / "datos" / "crudos"
ENTRADA = RAIZ / "datos" / "documentos" / "centros_amigables" / "Directorio_Servicios_Amigables_2023.pdf"
MARGINACION = CRUDOS / "conapo_marginacion" / "IMM_2020.csv"
SALIDA = CRUDOS / "servicios_gobierno.csv"
SALIDA_SIN = CRUDOS / "servicios_gobierno_sin_empate.csv"

PAG_INDICE = 3           # página (base 1) del índice
PAG_DATOS = (4, 172)     # primera y última página con tabla (base 1)
DESFASE = 3              # página PDF = página impresa + 3
CUTOFF = 0.88

TIPO = "centro_amigable"
INSTITUCION = "Secretaría de Salud"

# Erratas / variantes del PDF → nombre normalizado del municipio en el IMM (revisado a mano).
# Clave: (estado canónico, municipio del PDF normalizado). Cada uso se imprime en stderr.
# "DZTIBALCHÉ" (Campeche) no se incluye: ese municipio no existe en el IMM 2020 (queda sin empate).
ALIAS = {
    ("Quintana Roo", "felipe cariillo puerto"): "felipe carrillo puerto",
    ("Michoacán", "tlalpujaua"): "tlalpujahua",
    ("Tlaxcala", "tototlac"): "totolac",
    ("Oaxaca", "heroica villa tezoatlan de segura y luna"):
        "heroica villa tezoatlan de segura y luna cuna de la independencia de oaxaca",
    ("Oaxaca", "villa de tututepec"): "villa de tututepec de melchor ocampo",
    ("Morelos", "jonacatepec"): "jonacatepec de leandro valle",
    ("Sinaloa", "el rosario"): "rosario",
    ("Veracruz", "medellin"): "medellin de bravo",
    ("Veracruz", "sayula"): "sayula de aleman",
    ("Veracruz", "zontecomatlan"): "zontecomatlan de lopez y fuentes",
    # Única fila sin sufijo de distrito (p. 104, unidad "Puerto Escondido"): Puerto Escondido está en
    # San Pedro Mixtepec del distrito 22 (Juquila), no en el del distrito 26. Decisión de Meyer, 2026-12-02.
    ("Oaxaca", "san pedro mixtepec"): "san pedro mixtepec dto 22",
}


def _n(t) -> str:
    t = unicodedata.normalize("NFKD", str(t).strip().lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def _estado(t) -> str:
    return estado_canonico(str(t)) or str(t).strip()


def _limpia(t) -> str:
    """Quita soft hyphen, saltos de línea y espacios repetidos."""
    t = str(t or "").replace("\xad", "").replace(" ", " ")
    return re.sub(r"\s+", " ", t).strip()


def _separa_distrito(muni: str) -> tuple[str, str]:
    """Separa el sufijo de distrito de Oaxaca ('X. DTO. 22 -', 'X- DISTR.26') → (base, número)."""
    m = re.search(r"[\s.\-–]*\b(?:DTO|DISTR|DISTRITO)\b\.?\s*(\d+)\s*[\-–.]*\s*$", muni, flags=re.I)
    if not m:
        return muni, ""
    return muni[:m.start()].strip(" .-–"), m.group(1)


def leer_indice(doc) -> list[tuple[str, int]]:
    """[(estado canónico, página inicial PDF base 1)] leído del índice y verificado con el encabezado."""
    lineas = [l.strip() for l in doc[PAG_INDICE - 1].get_text().splitlines() if l.strip()]
    indice, nombre = [], None
    for l in lineas:
        if l.isdigit() and nombre:
            indice.append((_estado(nombre), int(l) + DESFASE))
            nombre = None
        elif not l.isdigit() and "ndice" not in l.lower().replace("í", "i") and not re.fullmatch(r"A\d+", l):
            nombre = l
    # Verificación: el encabezado del estado debe aparecer en su página inicial.
    for estado, pag in indice:
        txt = _n(doc[pag - 1].get_text())
        buscado = _n(estado)
        if buscado not in txt and not (estado == "Estado de México" and "mexico" in txt):
            sys.exit(f"❌ No aparece el encabezado de {estado} en la p. {pag} del PDF")
    return indice


def estado_de_pagina(indice, pag: int) -> str:
    est = ""
    for e, p in indice:
        if p <= pag:
            est = e
    return est


def leer_filas(doc, indice) -> list[dict]:
    """Una dict por fila de datos: estado, municipio, nombre, colonia, página."""
    filas = []
    descartadas: list[int] = []
    for pag in range(PAG_DATOS[0], PAG_DATOS[1] + 1):
        estado = estado_de_pagina(indice, pag)
        for tabla in doc[pag - 1].find_tables().tables:
            crudas = tabla.extract()   # una sola vez por tabla (es lento)
            col = _col_colonia(crudas)
            for fila in crudas:
                celdas = [_limpia(c) for c in fila]
                if "MUNICIPIO" in celdas[0].upper() or celdas[0].upper().startswith("DATOS DE"):
                    continue   # encabezados
                if not celdas[0] and not celdas[1]:
                    descartadas.append(pag)   # filas residuales (encabezado de página mal extraído), sin datos
                    continue
                colonia = celdas[col] if col is not None and col < len(celdas) else ""
                filas.append({"pag": pag, "estado": estado, "muni": celdas[0], "nombre": celdas[1],
                              "colonia": colonia})
    print(f"Filas residuales descartadas (sin municipio ni nombre): {len(descartadas)}", file=sys.stderr)
    return filas


def _col_colonia(crudas):
    """Índice de la columna COLONIA según la fila de encabezado de esa tabla (10 u 11 columnas)."""
    for fila in crudas:
        celdas = [_limpia(c).upper() for c in fila]
        if celdas and "MUNICIPIO" in celdas[0]:
            for i, c in enumerate(celdas):
                if "COLONIA" in c:
                    return i
    return None


def cargar_imm():
    """(índice llave→cve, repetidos, municipios por estado)."""
    with open(MARGINACION, encoding="utf-8-sig", newline="") as f:
        filas = list(csv.DictReader(f))
    llaves = [(_estado(r["NOM_ENT"]), _n(r["NOM_MUN"])) for r in filas]
    cve = [r["CVE_MUN"].zfill(5) for r in filas]
    cuenta = Counter(llaves)
    repetidos = {k for k, c in cuenta.items() if c > 1}
    indice = {k: v for k, v in zip(llaves, cve) if k not in repetidos}
    por_estado: dict[str, list[str]] = {}
    for (e, m) in cuenta:
        por_estado.setdefault(e, []).append(m)
    return indice, repetidos, por_estado


def asignar(estado: str, muni: str, indice, repetidos, por_estado):
    """→ (cve | None, metodo, detalle). metodo: exacto / alias / distrito / difflib / motivo de fallo."""
    m = _n(muni)
    if not m:
        return None, "sin_municipio", ""
    k = (estado, m)
    if k in repetidos:
        return None, "ambiguo_en_imm", ""
    if k in indice:
        return indice[k], "exacto", ""
    if k in ALIAS:
        ka = (estado, ALIAS[k])
        if ka in indice:
            return indice[ka], "alias", ALIAS[k]
    # El IMM nombra los homónimos de Oaxaca como "San Juan Mixtepec -Dto. 26": se reconstruye esa llave.
    base, num = _separa_distrito(muni)
    if num:
        kd = (estado, _n(f"{base} dto {int(num)}"))
        if kd in indice:
            return indice[kd], "distrito", kd[1]
        m = _n(base)
    # Sin sufijo pero el IMM sólo lo trae con distrito → homónimos: no se adivina.
    homonimos = [x for x in por_estado.get(estado, []) if re.fullmatch(re.escape(m) + r" dto \d+", x)]
    if homonimos:
        return None, "ambiguo_distrito", " | ".join(sorted(homonimos))
    cand = difflib.get_close_matches(m, por_estado.get(estado, []), n=2, cutoff=CUTOFF)
    if len(cand) == 2 and difflib.SequenceMatcher(None, m, cand[0]).ratio() == \
            difflib.SequenceMatcher(None, m, cand[1]).ratio():
        return None, "difflib_ambiguo", f"{cand[0]} | {cand[1]}"
    if cand:
        kc = (estado, cand[0])
        if kc in repetidos:
            return None, "ambiguo_en_imm", cand[0]
        return indice[kc], "difflib", cand[0]
    return None, "sin_coincidencia", ""


def main() -> None:
    for f in (ENTRADA, MARGINACION):
        if not f.exists():
            sys.exit(f"❌ Falta {f.relative_to(RAIZ)}")

    doc = pymupdf.open(ENTRADA)
    indice_est = leer_indice(doc)
    filas = leer_filas(doc, indice_est)
    indice, repetidos, por_estado = cargar_imm()

    ok, sin = [], []
    metodos = Counter()
    for f in filas:
        cve, metodo, detalle = asignar(f["estado"], f["muni"], indice, repetidos, por_estado)
        metodos[metodo] += 1
        if metodo in ("alias", "distrito", "difflib"):
            print(f"[{metodo}] {f['estado']}: {f['muni']!r} → {detalle!r} ({cve}) p.{f['pag']}", file=sys.stderr)
        fuente = f"Directorio de Servicios Amigables 2023, p. {f['pag']}"
        if cve:
            ok.append({"cve_mun": cve, "tipo": TIPO, "nombre": f["nombre"], "institucion": INSTITUCION,
                       "localidad": f["colonia"], "fuente": fuente})
        else:
            sin.append({"estado": f["estado"], "municipio_pdf": f["muni"], "nombre": f["nombre"],
                        "localidad": f["colonia"], "fuente": fuente, "motivo": metodo + (f": {detalle}" if detalle else "")})

    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    with open(SALIDA, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["cve_mun", "tipo", "nombre", "institucion", "localidad", "fuente"])
        w.writeheader()
        w.writerows(ok)
    with open(SALIDA_SIN, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["estado", "municipio_pdf", "nombre", "localidad", "fuente", "motivo"])
        w.writeheader()
        w.writerows(sin)

    total = len(filas)
    print(f"Filas leídas: {total}")
    print("Filas por estado:")
    for e, c in sorted(Counter(f["estado"] for f in filas).items()):
        print(f"  {e}: {c}")
    print(f"Filas con cve_mun: {len(ok)} ({100 * len(ok) / total:.1f} %)")
    print(f"  por empate exacto: {metodos['exacto']} · distrito: {metodos['distrito']} · "
          f"alias: {metodos['alias']} · difflib: {metodos['difflib']}")
    print(f"Sin empate: {len(sin)}  {dict((k, v) for k, v in metodos.items() if k not in ('exacto', 'alias', 'distrito', 'difflib'))}")
    print(f"Municipios distintos con cobertura: {len({r['cve_mun'] for r in ok})}")
    print(f"→ {SALIDA.relative_to(RAIZ)}\n→ {SALIDA_SIN.relative_to(RAIZ)}")


if __name__ == "__main__":
    main()
