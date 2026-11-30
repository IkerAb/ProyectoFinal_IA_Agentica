# Mi dataset

- **Qué quiero que aprenda el modelo:** escribir un importe en pesos mexicanos «con letra», como en un cheque o en el campo *importe con letra* de una factura: `$1,482.50` → `MIL CUATROCIENTOS OCHENTA Y DOS PESOS 50/100 M.N.`
- **Ruta:** texto
- **Fuente:** generado por mí con `generar_texto_zip.py` (reglas de numeración del español: apócope «UN»/«VEINTIÚN», «CIEN»/«CIENTO», «UN MILLÓN DE PESOS», «PESO» en singular).
- **Licencia:** dominio público (CC0); datos sintéticos, sin información personal.
- **Cuántos ejemplos y cómo los elegí:** 600 importes únicos con semilla 26: 10 % casos difíciles (1, 21, 100, 101, 1000, millones exactos…) y 90 % log-uniforme entre $1 y $9,999,999. El 35 % sin centavos. La entrada varía de formato (`$1,234.56`, `1234.56`, `$1,234.56 MXN`). Los 4 prompts de `prompts.txt` no están en `datos.jsonl`.
- **Qué espero ver:** el Qwen base suele equivocarse en el formato (`00/100 M.N.`, mayúsculas) y en números largos; con LoRA el exact match debería subir mucho.
