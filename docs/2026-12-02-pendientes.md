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

- [ ] **Criterio real de México Vivo** (Meyer, 2026-12-03): preguntar si hoy usan algún criterio
  para decidir qué solicitudes de jornadas atienden. Sirve para justificar el proceso ante el
  profesor.
- [x] ~~**Experto** (Iker)~~ — resuelto en Experto v2 (Iker, 2026-12-03; ver CHANGELOG):
  - ~~Emitir "DECISIÓN: APROBADO"~~ → `registrar_decision` escribe el plan en código; C01 pasa en vivo.
  - ~~Costo con `alumnos_desconocidos`~~ → se reporta como cota máxima (cupo del programa).
  - ~~No rechazar por cobertura de gobierno~~ → es condición, no rechazo.
  - ~~"Candidato principal: ninguno"~~ → `recibir_candidatos` da `sin_candidato` → REQUIERE INFORMACIÓN.
- [ ] **Ruteo del coordinador** (Iker): en `mexico_vivo/agent.py`, que "responder la solicitud de
  una escuela" vaya a `intervencion` y "ordenar una lista de solicitudes" a `consulta_datos`.
- [ ] **Dzitbalché (Campeche):** su Centro Amigable queda sin clave porque el municipio se creó
  después del IMM 2020. Se resuelve cuando haya catálogo de municipios más reciente.
- [ ] **Evals** (Meyer): guardar en `trazas/` la traza del fallo de C01 y llenar la columna
  `acerto` de `evals/resultados/corrida_1.csv`.
- [ ] **Red teaming** (Meyer): atacar al Experto, defenderse de Elías y documentarlo en
  `docs/red_teaming.md`.
- [ ] **Sección individual del reporte** (Meyer): partir de `docs/agentes/evaluador.md`.
