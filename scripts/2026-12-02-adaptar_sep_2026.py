"""Adapta el Catálogo de Centros de Trabajo SEP 2026 al formato que lee preparar_datos_publicos.py.

El catálogo 2026 (cnct2026.csv, datos.gob.mx) cambió respecto a ediciones anteriores:
  - NO trae clave de municipio: sólo nombres (inmueble_c_nom_ent, inmueble_c_nom_mun).
  - El nivel viene en tiponivelsub_c_servicion2 ("secundaria", "media superior", …).
  - NO trae alumnos, internet, computadoras, correo ni teléfono (eso vive en la estadística 911).

Este script asigna la clave INEGI de 5 dígitos empatando (estado, municipio) contra el índice de
marginación de CONAPO 2020, que sí trae claves. Los nombres que se repiten dentro de un estado
(p. ej. "San Pedro Mixtepec" en Oaxaca) son ambiguos y se excluyen en vez de adivinar.

Entrada:  datos/crudos/sep_escuelas/cnct2026.csv
          datos/crudos/conapo_marginacion/IMM_2020.csv   (claves y nombres de municipio)
Salida:   datos/crudos/sep_escuelas/sep_cct_2026_adaptado.csv
          (CLAVECCT, NOMBRECT, NIVEL, CONTROL, CVE_MUN, NOM_LOC) → lo encuentra el cargador por "cct"

Uso:
  python scripts/2026-12-02-adaptar_sep_2026.py
  python scripts/preparar_datos_publicos.py
"""

import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
from mexico_vivo.tools.rag import estado_canonico  # noqa: E402

CRUDOS = RAIZ / "datos" / "crudos"
ENTRADA = CRUDOS / "sep_escuelas" / "cnct2026.csv"
MARGINACION = CRUDOS / "conapo_marginacion" / "IMM_2020.csv"
SALIDA = CRUDOS / "sep_escuelas" / "sep_cct_2026_adaptado.csv"

TIPOS_ESCUELA = {"escuela", "plantel (media superior)"}
NIVEL = {"secundaria": "secundaria", "media superior": "bachillerato"}


def _n(t) -> str:
    t = unicodedata.normalize("NFKD", str(t).strip().lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def _estado(t) -> str:
    return estado_canonico(str(t)) or str(t).strip()


def main() -> None:
    for f in (ENTRADA, MARGINACION):
        if not f.exists():
            sys.exit(f"❌ Falta {f.relative_to(RAIZ)} (ver docs/2026-12-02-pendientes.md)")

    mar = pd.read_csv(MARGINACION, dtype=str)
    mar["cve"] = mar["CVE_MUN"].str.zfill(5)
    claves = [(_estado(e), _n(m)) for e, m in zip(mar["NOM_ENT"], mar["NOM_MUN"])]
    repetidos = {k for k, c in Counter(claves).items() if c > 1}
    indice = {k: cve for k, cve in zip(claves, mar["cve"]) if k not in repetidos}

    sep = pd.read_csv(ENTRADA, dtype=str, encoding="utf-8-sig", low_memory=False)
    total = len(sep)
    sep = sep[sep["c_tipo"].isin(TIPOS_ESCUELA) & sep["tiponivelsub_c_servicion2"].isin(NIVEL)]
    llave = [(_estado(e), _n(m)) for e, m in zip(sep["inmueble_c_nom_ent"], sep["inmueble_c_nom_mun"])]
    sep = sep.assign(_llave=llave, CVE_MUN=[indice.get(k) for k in llave])

    ambiguas = sep[sep["_llave"].isin(repetidos)]
    sin_match = sep[sep["CVE_MUN"].isna() & ~sep["_llave"].isin(repetidos)]
    ok = sep[sep["CVE_MUN"].notna()]

    salida = pd.DataFrame({
        "CLAVECCT": ok["cv_cct"].str.strip(),
        "NOMBRECT": ok["c_nombre"].str.strip(),
        "NIVEL": ok["tiponivelsub_c_servicion2"].map(NIVEL),
        "CONTROL": ok["sostenimiento_c_control"],
        "CVE_MUN": ok["CVE_MUN"],
        "NOM_LOC": ok["inmueble_c_nom_loc"],
    }).drop_duplicates("CLAVECCT")
    salida.to_csv(SALIDA, index=False)

    print(f"  catálogo: {total:,} centros de trabajo → {len(sep):,} secundarias/bachilleratos")
    print(f"  con clave de municipio: {len(salida):,} ({100 * len(ok) / max(len(sep), 1):.1f}%)")
    print(f"  excluidas por nombre ambiguo en el estado: {len(ambiguas):,} "
          f"({ambiguas['_llave'].nunique()} municipios)")
    print(f"  excluidas sin empate (municipios nuevos o renombrados después de 2020): {len(sin_match):,}")
    for (edo, mun), n in sin_match["_llave"].value_counts().head(10).items():
        print(f"     {edo} · {mun}: {n}")
    print("  ⚠️  El catálogo 2026 no trae alumnos, internet, computadoras, correo ni teléfono: "
          "esas columnas quedan en 0/vacías hasta unir la estadística 911.")
    print(f"✅ {SALIDA.relative_to(RAIZ)}")


if __name__ == "__main__":
    main()
