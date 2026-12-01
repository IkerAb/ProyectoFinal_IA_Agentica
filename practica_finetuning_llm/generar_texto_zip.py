"""Genera texto.zip para el Notebook 4 (fine-tuning de un LLM con LoRA).

Tarea: escribir un importe en pesos "con letra", como en un cheque o en el
campo «importe con letra» de una factura mexicana.
    $1,482.50  ->  MIL CUATROCIENTOS OCHENTA Y DOS PESOS 50/100 M.N.

Las respuestas se calculan con reglas, así que son 100 % correctas y el
exact match del notebook es una métrica justa.

Uso:  python generar_texto_zip.py   (crea texto.zip junto a este script)
"""
import json
import random
import zipfile
from pathlib import Path

N = 600          # ejemplos (el notebook pide mínimo 200)
SEMILLA = 26

UNIDADES = ["", "UNO", "DOS", "TRES", "CUATRO", "CINCO", "SEIS", "SIETE",
            "OCHO", "NUEVE", "DIEZ", "ONCE", "DOCE", "TRECE", "CATORCE",
            "QUINCE", "DIECISÉIS", "DIECISIETE", "DIECIOCHO", "DIECINUEVE",
            "VEINTE", "VEINTIUNO", "VEINTIDÓS", "VEINTITRÉS", "VEINTICUATRO",
            "VEINTICINCO", "VEINTISÉIS", "VEINTISIETE", "VEINTIOCHO",
            "VEINTINUEVE"]
DECENAS = ["", "", "", "TREINTA", "CUARENTA", "CINCUENTA", "SESENTA",
           "SETENTA", "OCHENTA", "NOVENTA"]
CENTENAS = ["", "CIENTO", "DOSCIENTOS", "TRESCIENTOS", "CUATROCIENTOS",
            "QUINIENTOS", "SEISCIENTOS", "SETECIENTOS", "OCHOCIENTOS",
            "NOVECIENTOS"]


def menor_mil(n: int) -> str:
    """0 < n < 1000 en palabras (forma plena: «UNO», «VEINTIUNO»)."""
    if n == 100:
        return "CIEN"
    c, resto = divmod(n, 100)
    partes = [CENTENAS[c]] if c else []
    if resto < 30:
        if resto:
            partes.append(UNIDADES[resto])
    else:
        d, u = divmod(resto, 10)
        partes.append(DECENAS[d] + (f" Y {UNIDADES[u]}" if u else ""))
    return " ".join(partes)


def apocopar(texto: str) -> str:
    """«UNO» -> «UN» y «VEINTIUNO» -> «VEINTIÚN» antes de un sustantivo."""
    if texto.endswith("VEINTIUNO"):
        return texto[:-len("VEINTIUNO")] + "VEINTIÚN"
    if texto.endswith("UNO"):
        return texto[:-3] + "UN"
    return texto


def entero_a_letra(n: int) -> str:
    """1 <= n < 1e9, apocopado al final (va seguido de «PESOS»)."""
    millones, resto = divmod(n, 1_000_000)
    miles, unidades = divmod(resto, 1000)
    partes = []
    if millones:
        partes.append("UN MILLÓN" if millones == 1
                      else apocopar(menor_mil(millones)) + " MILLONES")
    if miles:
        partes.append("MIL" if miles == 1 else apocopar(menor_mil(miles)) + " MIL")
    if unidades:
        partes.append(apocopar(menor_mil(unidades)))
    return " ".join(partes)


def importe_con_letra(centavos: int) -> str:
    pesos, cent = divmod(centavos, 100)
    letra = entero_a_letra(pesos)
    # «UN MILLÓN DE PESOS», «DOS MILLONES DE PESOS» (millones exactos)
    de = " DE" if pesos >= 1_000_000 and pesos % 1_000_000 == 0 else ""
    moneda = "PESO" if pesos == 1 else "PESOS"
    return f"{letra}{de} {moneda} {cent:02d}/100 M.N."


def formatear(centavos: int, rng: random.Random) -> str:
    """El importe escrito de varias formas, como llega en la vida real."""
    pesos, cent = divmod(centavos, 100)
    con_comas = f"{pesos:,}.{cent:02d}"
    sin_comas = f"{pesos}.{cent:02d}"
    return rng.choice([f"${con_comas}", f"${con_comas}", f"${con_comas} MXN",
                       f"{sin_comas}", f"${sin_comas}"])


def sortear_centavos(rng: random.Random) -> int:
    """Importes de varias magnitudes (de $1 a $9.9 M), con casos difíciles."""
    tipo = rng.random()
    if tipo < 0.10:      # casos especiales: 1, 21, 100, 1000, millones...
        pesos = rng.choice([1, 21, 31, 100, 101, 121, 500, 700, 900, 1000,
                            1001, 21_000, 100_000, 101_000, 1_000_000,
                            2_000_000, 1_000_001, 2_100_000])
    else:                # log-uniforme entre 1 y 10 millones
        digitos = rng.choice([1, 2, 3, 4, 4, 5, 5, 6, 6, 7])
        pesos = rng.randint(10 ** (digitos - 1), 10 ** digitos - 1)
    cent = 0 if rng.random() < 0.35 else rng.randint(1, 99)
    return pesos * 100 + cent


def main():
    rng = random.Random(SEMILLA)
    prompts_lab = [1482_50, 21_021_00, 1_000_000_00, 357_99]  # para prompts.txt
    vistos = set(prompts_lab)
    datos = []
    while len(datos) < N:
        c = sortear_centavos(rng)
        if c in vistos:
            continue
        vistos.add(c)
        datos.append({"prompt": f"Escribe el importe con letra: {formatear(c, rng)}",
                      "completion": importe_con_letra(c)})

    prompts = [f"Escribe el importe con letra: ${c // 100:,}.{c % 100:02d}"
               for c in prompts_lab]
    leeme = f"""# Mi dataset

- **Qué quiero que aprenda el modelo:** escribir un importe en pesos mexicanos «con letra», como en un cheque o en el campo *importe con letra* de una factura: `$1,482.50` → `MIL CUATROCIENTOS OCHENTA Y DOS PESOS 50/100 M.N.`
- **Ruta:** texto
- **Fuente:** generado por mí con `generar_texto_zip.py` (reglas de numeración del español: apócope «UN»/«VEINTIÚN», «CIEN»/«CIENTO», «UN MILLÓN DE PESOS», «PESO» en singular).
- **Licencia:** dominio público (CC0); datos sintéticos, sin información personal.
- **Cuántos ejemplos y cómo los elegí:** {N} importes únicos con semilla {SEMILLA}: 10 % casos difíciles (1, 21, 100, 101, 1000, millones exactos…) y 90 % log-uniforme entre $1 y $9,999,999. El 35 % sin centavos. La entrada varía de formato (`$1,234.56`, `1234.56`, `$1,234.56 MXN`). Los 4 prompts de `prompts.txt` no están en `datos.jsonl`.
- **Qué espero ver:** el Qwen base suele equivocarse en el formato (`00/100 M.N.`, mayúsculas) y en números largos; con LoRA el exact match debería subir mucho.
"""
    salida = Path(__file__).with_name("texto.zip")
    with zipfile.ZipFile(salida, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("datos.jsonl", "".join(json.dumps(e, ensure_ascii=False) + "\n"
                                          for e in datos))
        z.writestr("prompts.txt", "\n".join(prompts) + "\n")
        z.writestr("LEEME.md", leeme)
    print(f"Listo: {salida} · {len(datos)} ejemplos · {len(prompts)} prompts")


if __name__ == "__main__":
    main()
