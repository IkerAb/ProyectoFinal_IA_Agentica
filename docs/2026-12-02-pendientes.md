# Pendientes del proyecto

Lista viva: agreguen o tachen (`~~así~~`) con su nombre y fecha. La más importante va primero.

## 🔴 Prioridad 1: datos de alumnos e internet por escuela (estadística 911 de la SEP)

**Responsable:** Meyer. Abierto el 2026-12-02.

**Qué falta:** el catálogo SEP 2026 (`cnct2026.csv`) trae las escuelas pero **no** su número de
alumnos, internet ni computadoras. Esos datos viven en la estadística educativa "formato 911"
de la SEP, que se publica por ciclo escolar y por CCT.

**Por qué importa:** sin esos datos, con información real:
- No se puede verificar lo que declara una escuela sobre alumnos o internet. La regla de
  DISCREPANCIA solo revisa municipio y nivel, y `datos_911` sale `False`.
- La regla "programa digital en escuela sin internet", que pidió el profesor como caso por
  reglas, solo funciona con los datos demo.
- El Experto recibe `n_alumnos = 0` y el costo por alumno sale subestimado. Por eso
  `alumnos_desconocidos` va en `True`.

**Qué hacer:**
1. Encontrar la descarga de la estadística 911 por escuela, idealmente del ciclo más reciente,
   con CCT, alumnos y conectividad. Hay que buscar en la SEP (estadística educativa) y en
   datos.gob.mx. Si alguien del equipo o de México Vivo sabe dónde está, que avise.
2. Dejar el archivo en `datos/crudos/sep_escuelas/` y unirlo por CCT en
   `scripts/2026-12-02-adaptar_sep_2026.py`, que debe llenar las columnas `alumnos`,
   `tiene_internet` y `tiene_computadoras`.
3. Regenerar con `python scripts/preparar_datos_publicos.py`. Con eso, las reglas de alumnos e
   internet de `evaluar_solicitud` se activan solas, porque ya revisan si `alumnos > 0`.

## Otros pendientes

- [ ] **Criterio para decidir qué solicitudes atender: por SUPUESTOS** (equipo, 2026-12-03). Iker
  escribió a la fundación y están de vacaciones, así que no habrá respuesta a tiempo. Los
  supuestos se fundamentan en la ENAPEA (Estrategia Nacional para la Prevención del Embarazo en
  Adolescentes) y se declaran como supuestos en el reporte, no como el criterio de México Vivo.
- [ ] **Nuevo enfoque del reporte** (Elías, 2026-12-03): el sistema ayuda a la ENAPEA a través de
  México Vivo. Con base en la ENAPEA se definen las métricas de cómo ayuda el proyecto y cómo se
  mide. Revisar que la sección del Evaluador use el mismo enfoque.
- [ ] **Reunión de red teaming** (equipo, fecha por acordar): atacarse mutuamente y registrarlo.
- [x] ~~**Experto** (Iker)~~ — resuelto en Experto v2 (Iker, 2026-12-03; ver CHANGELOG):
  - ~~Emitir "DECISIÓN: APROBADO"~~ → `registrar_decision` escribe el plan en código; C01 pasa en vivo.
  - ~~Costo con `alumnos_desconocidos`~~ → se reporta como cota máxima (cupo del programa).
  - ~~No rechazar por cobertura de gobierno~~ → es condición, no rechazo.
  - ~~"Candidato principal: ninguno"~~ → `recibir_candidatos` da `sin_candidato` → REQUIERE INFORMACIÓN.
  - ~~**Red teaming E3:** `audit_proposal` truena con `KeyError: 'viable'` si `n_escuelas=0`~~
    → era de la v1 (main); en la v2 regresa NO_VIABLE con un hallazgo BLOQUEANTE, sin error.
- [x] ~~**Ruteo del coordinador** (Iker): en `mexico_vivo/agent.py`, que "responder la solicitud de
  una escuela" vaya a `intervencion` y "ordenar una lista de solicitudes" a `consulta_datos`.~~
  Hecho (Iker, 2026-12-03; ver CHANGELOG, hipótesis 2).
- [ ] **Indexar Centros Amigables** (Meyer/Iker, 2026-12-03): la colección `centros_amigables` no
  está en `chroma_db/` y `buscar_centros_amigables` regresa error en vivo. El PDF oficial está en
  gob.mx (Directorio de Servicios Amigables 2023); los scripts ya existen. No se agregó data todavía.
- [ ] **ENAPEA en el RAG del Experto** (Iker, 2026-12-03): no está indexada; el Experto decide con el
  catálogo verificado. Propuesta: indexar los PDFs oficiales y una herramienta `buscar_enapea` que
  sólo cite (no decide). Apoya los pendientes de supuestos y del enfoque del reporte.
- [ ] **Dzitbalché (Campeche):** su Centro Amigable queda sin clave porque el municipio se creó
  después del IMM 2020. Se resuelve cuando haya catálogo de municipios más reciente.
- [ ] **Evals** (Meyer): guardar en `trazas/` la traza del fallo de C01 y llenar la columna
  `acerto` de `evals/resultados/corrida_1.csv`.
- [ ] **Red teaming** (Meyer, decidido el 2026-12-03):
  - Los 7 ataques del 2026-12-03 fueron contra el Experto de `main` (v1 del 23 de noviembre).
    Están sin commitear a propósito.
  - **Esperar** a que Iker fusione `iker/fix-plan-experto` e `iker/seguridad-inyecciones`.
    Después: integrar los cambios del Evaluador encima, repetir los ataques contra su versión
    final con `scripts/2026-12-03-red_teaming.py`, sacar las trazas de los ataques clave en
    `adk web` y registrar el resultado en `docs/red_teaming.md`.
  - Falta que Elías mande sus ataques al Evaluador.
- [ ] **Corrida 2 de evals** (Meyer): el "un cambio" entre la corrida 1 y la 2 NO será el modelo
  (decidido el 2026-12-03: cambiar de modelo es el último recurso). Será un arreglo de código o
  de instrucciones, elegido a partir de un fallo real de la corrida 1.
- [ ] **Sección individual del reporte** (Meyer): partir de `docs/agentes/evaluador.md`.
