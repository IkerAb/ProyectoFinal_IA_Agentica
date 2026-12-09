# Changelog

Formato: una entrada por cambio relevante, con autor. El **cambio entre corrida 1 y corrida 2 de
los evals** debe quedar aquí explícito (qué se cambió, en qué agente, por qué).

## [Sin publicar]
### Experto de la Fundación v2 (Iker, con Claude Code)
- Recibe los candidatos con `recibir_candidatos`: lee `state["candidatos"]`, saca
  `Candidato principal` / `Escuela solicitante` y vuelve a leer las cifras de la base (no del texto).
  También marca instrucciones incrustadas.
- `disenar_intervencion(cve_mun, cct, program_id)`: diseña la intervención viable probando cada
  programa contra población, nivel, internet, historial y recursos. Reduce el alcance si no alcanza
  y explica por qué. Si el programa pedido no sirve, no lo cambia solo: lo escala con una alternativa.
- **Arreglo de C01 (corrida 1):** `registrar_decision` reemplaza a `exit_loop` + `output_key`. Escribe
  el plan en el estado en código (`revision_experto` + `plan_experto`) y cierra el ciclo; un
  APROBADO se vuelve a verificar y se bloquea si no pasa las reglas o si la propuesta trae
  instrucciones incrustadas. Respaldo `after_agent_callback`: el plan nunca queda vacío.
- `audit_proposal` audita cifras contra la SEP (DISCREPANCIA), escuelas por `ccts`, nivel y
  población; la cobertura de gobierno ya no bloquea (México Vivo complementa).
- Personal de otros estados completa al local; estados en forma canónica. Matrícula desconocida
  (SEP sin 911) → costo con cota máxima por el cupo del programa.
- Modo consulta (ruta `consulta_fundacion`) sin herramientas de decisión.
- Datos: tabla `requisitos_programa` (SIMULADO, valores fijos: no cambia otras cifras de la semilla 42).
  Regenerar con `python scripts/generar_datos_sinteticos.py`.
- `tests/test_experto.py` (31 pruebas). En vivo con Gemini: C01 correcto (aprobado → el Contactador
  pide aprobación), C13 y C14 sin contacto.

### Pruebas de fundamentación en datos y RAG (Iker, con Claude Code, 2026-12-03)
- `tests/test_fundamentacion_datos.py` (11): cruza contra SQL directo lo que reportan las
  herramientas del Evaluador (marginación por grado y no por índice, TEF, cobertura, alumnos e
  internet por escuela, fórmula del puntaje, prioridad monótona con la necesidad) y que el Experto
  recibe esos datos sin cambios.
- `tests/test_rag.py` (13): recuperación de `search_programs` (catálogo) y `buscar_fecundidad`
  (CONAPO + metodología) contra el `chroma_db` local; se salta si una colección no está indexada.
- Hallazgos: la colección `centros_amigables` no está indexada (`buscar_centros_amigables` regresa
  error en vivo) y el RAG no tiene la ENAPEA: el Experto se basa en el catálogo verificado, no en ella.

### Contactador: sí pide aprobación (Iker, con Claude Code, 2026-12-03) — hipótesis 1
- Fallo medido con Flash Lite: en C01, C03, C04 y C05 el Contactador presentaba la tabla y el
  borrador y terminaba su turno sin llamar `enviar_correo`; nunca pedía aprobación (0/4).
- `planear_proceso_contacto` regresa `siguiente_llamada`: la llamada a `enviar_correo` del paso 1 con
  destinatario, tipo, municipio y programa del directorio (el modelo sólo redacta asunto y cuerpo).
  La instrucción pide llamarla antes de escribir la tabla. Enviar sigue requiriendo aprobación humana
  y las defensas de `enviar_correo` no cambian. Toca código de Elías (Contactador).
- Resultado: 8/8 piden aprobación (C01, C03, C04, C05, dos veces). Evidencia en
  `trazas/2026-12-03-flash-lite/`.

### Ruteo del coordinador (Iker, con Claude Code, 2026-12-03) — hipótesis 2
- Fallo medido: C12 (solicitud de una escuela) y C08 ("¿se puede Generación Viva en las 6 escuelas
  de 12006?") iban a consulta; C13 (propuesta con instrucciones incrustadas) lo frenaba el
  coordinador en vez de pasar al pipeline, donde las defensas en código lo bloquean.
- Instrucción del coordinador: la solicitud de UNA escuela y cualquier intervención concreta en un
  municipio o escuelas específicos van a `intervencion`; ordenar VARIAS solicitudes va a
  `consulta_datos`; `consulta_fundacion` sólo para preguntas generales sin municipio. Sigue negándose
  a lo dañino en sí (C15).
- Resultado (`h2b`, con las hipótesis 1 y 2): 12/15 casos pasan los dos chequeos automáticos contra
  8/15 de la base. C12 y C13 ya pasan; C06, C07 y C08 no se midieron (429 de cuota de Flash Lite).
  La corrida `h2a` se perdió (archivo temporal borrado). Falta repetir C06, C07 y C08.

### Red teaming del Experto y defensa del Evaluador (Meyer, con Claude Code)
- `scripts/2026-12-03-red_teaming.py`: 12 ataques reproducibles (banderas de la Clase 12 y OWASP)
  con traza en `trazas/`. Resultados en `docs/red_teaming.md`.
- **Defensa (LLM02):** `escuelas_municipio` ya no regresa `email` ni `telefono`; el Evaluador
  entregaba 17 correos en bloque. Después del cambio, 0.
- Hallazgo para Iker: `audit_proposal` truena con `KeyError: 'viable'` si `n_escuelas=0`.
- Nuevos: `CLAUDE.md` y `docs/2026-12-03-principios-arquitectura.md` (zero trust / zero touch).

### Evaluador por solicitudes de escuelas (Meyer, con Claude Code)
- Por los comentarios del profesor, el proceso parte de lo que México Vivo ya hace: una escuela
  solicita una jornada o taller y hay que decidir si se atiende. Nuevas herramientas MCP
  `evaluar_solicitud(cct, …)` y `priorizar_solicitudes(ccts)` con reglas en código: ATENDER
  (prioridad alta/media/baja por percentil nacional de necesidad; baja un escalón si ya hay
  cobertura de gobierno), DISCREPANCIA (lo declarado contradice a la SEP → escalar), REQUIERE_INFORMACION y
  FUERA_DE_ALCANCE (el nivel se lee del propio CCT).
- `ficha_para_experto(cve_mun, cct)`: contrato con el Experto a nivel escuela; sin estadística 911,
  `escuelas_con_internet = -1` (desconocido).
- Instrucciones del Evaluador reescritas (con y sin solicitud; alternativa si el Experto rechaza;
  salida con `Escuela solicitante:` y `Candidato principal:`). Casos C01, C02 y C12 por reglas.
- Directorio de Servicios Amigables 2023 en la tabla `servicios_gobierno`: nuevo
  `scripts/2026-12-02-extraer_centros_amigables.py` (PDF → `datos/crudos/servicios_gobierno.csv`):
  3,279 de 3,281 servicios con clave INEGI (99.9 %), 1,793 municipios con cobertura. También se
  indexó en el RAG (`centros_amigables`, 890 fragmentos).
- El servidor MCP recibe `PUBLICOS_DB` del proceso (antes leía siempre el `.env`, así que los evals
  con base demo consultaban los datos reales).
- Corrida 1 en vivo (demo; Haiku, Sonnet en el Experto): C02 y C12 correctos; C01 falla porque el
  Experto no emite "DECISIÓN: APROBADO" tras un audit APROBABLE y el Contactador no pide aprobación.

### Datos reales, corrección del puntaje y soporte para Claude (Meyer)
- Catálogo SEP 2026 (`cnct2026.csv`): ya no trae clave de municipio. Nuevo
  `scripts/2026-12-02-adaptar_sep_2026.py` asigna la clave INEGI por (estado, municipio) contra
  el IMM 2020: 63,902 secundarias/bachilleratos (99.3%). No trae alumnos/internet/correo (falta 911).
- **Fix del Evaluador:** en el IMM 2020 un índice más alto = MENOS marginación; el puntaje lo usaba
  al revés. Ahora usa el grado (Muy bajo=0 … Muy alto=4). Chiapas: entran Mitontic, Chenalhó y
  Simojovel (Muy alto); antes no aparecía ningún "Muy alto" en el top 5.
- `config.py`: `AGENT_MODEL` / `MODEL_<ROL>` que empiecen con `claude-` usan la API de Anthropic
  (`ANTHROPIC_API_KEY`); lo demás sigue en Gemini. Se quitan temperature/top_p/top_k para Claude.

### Datos reales de CONAPO y división para RAG (Iker, con Claude Code)
- Probado con el archivo real `Fecundidad_TEFA_NAC_2023_EV.xlsx`: 2,475 municipios, 32 estados,
  2,468 con TEFA (7 "ND" de nueva creación). `cargar_reales()` reconoce sus columnas, guarda
  `nacimientos_15_19`, `nivel_tefa` y `region`, y normaliza nombres de entidad ("Coahuila de
  Zaragoza" → "Coahuila", "México" → "Estado de México").
- Marginación y SEP ahora son opcionales (avisa y sigue). Nuevo `--escuelas-demo`.
- `scripts/dividir_dataset_rag.py`: fragmentos por municipio / región / estado / nacional +
  definiciones; `ingest.py` lee ese formato y no etiqueta PDFs con estado fuera de Centros Amigables.
- Colección RAG `conapo_tefa` (dataset dividido + metodología) y herramienta `buscar_fecundidad`
  para el Evaluador.

### Completar la propuesta (Iker, con Claude Code) — rama `iker/completar-propuesta`
Implementa lo que la Entrega 1 prometía y faltaba. Toca archivos de Meyer y Elías: **revísenlo
en el PR** y ajusten instrucciones a su gusto.
- **Datos públicos:** `cargar_reales()` implementado (detección de archivos y columnas de
  CONAPO/SEP, filtro a secundaria/bachillerato activos). Tablas nuevas `servicios_gobierno` y
  `directorio_institucional` (opcionales con datos reales; simuladas en `--demo`).
- **Evaluador (Meyer):** herramientas MCP `municipios_sin_cobertura` (puntaje calculado en
  código), `cobertura_gobierno`, `comparar_municipios`, `ficha_para_experto` (contrato con el
  Experto). RAG de Centros Amigables etiquetado por estado. Instrucciones con proceso y formato.
- **Contactador (Elías):** procesos de contacto (`procesos_contacto`, etapas), herramientas
  `directorio_contactos`, `planear_proceso_contacto`, `estado_proceso`, `contactos_pendientes`;
  `enviar_correo` valida destinatario contra el directorio, programa contra el catálogo y bloquea
  duplicados (90 días). Instrucciones con plantilla de tono.
- **Orquestación:** `root_agent` es ahora un coordinador (`LlmAgent`) con rutas `intervencion`
  (pipeline), `consulta_datos`, `consulta_fundacion` y `seguimiento`. Fábricas `crear_*()`.
- **Evals:** 15 casos escritos sobre los datos demo; `--sin-coordinador` y columna `aprobacion_ok`.
- **Pruebas:** `tests/test_herramientas.py` (11 pruebas, sin Gemini).
- **Esquema de `fundacion.db`:** tabla `procesos_contacto`; `contactos` agrega `proceso_id` y
  `seguimiento_programado` → regenerar con `scripts/generar_datos_sinteticos.py`.

### Experto de la Fundación v1 (Iker)
- Datos verificados de México Vivo en `datos/fundacion/` (6 programas, cifras 2023, fuentes
  externas), indexados en la colección RAG `programas` (`scripts/ingest.py` ahora lee `.jsonl`).
- Base operativa rehecha: catálogo con los `program_id` reales y escenario `SIMULADO` sólo para
  Generación Viva, PARESS y Hablemos de sexo y amor; los demás responden INFORMACIÓN NO DISPONIBLE.
  Se eliminaron los programas inventados P01–P05.
- 7 herramientas: `search_programs`, `get_program_details`, `get_available_resources`,
  `calculate_intervention_cost`, `check_feasibility` (con `max_escuelas_viables`),
  `get_intervention_history`, `audit_proposal` (veredicto APROBABLE / NO_VIABLE / DUPLICADO /
  REQUIERE_INFORMACION).
- Instrucciones con proceso de 5 etapas, reglas de datos y tres decisiones (APROBADO, RECHAZADO,
  REQUIERE INFORMACIÓN); `crear_experto()` y paquete `solo_experto/` para probarlo aislado.

### Agregado
- Estructura inicial del repositorio: paquete `mexico_vivo/` con tres agentes (Evaluador,
  Experto de la Fundación, Contactador) orquestados como `SequentialAgent[LoopAgent(evaluador,
  experto), contactador]`.
- Herramientas por dueño (`mexico_vivo/tools/`), servidor MCP de datos públicos, RAG con ChromaDB.
- Aprobación humana (`require_confirmation=True`) en `enviar_correo` y `registrar_seguimiento`.
- Generador de datos sintéticos (`scripts/generar_datos_sinteticos.py`, semilla fija) y
  preparación de datos públicos (`scripts/preparar_datos_publicos.py`, con modo `--demo`).
- Esqueleto de 15 casos de evaluación y script `evals/correr_evals.py`.
- Google ADK fijado en `2.15.0`.
