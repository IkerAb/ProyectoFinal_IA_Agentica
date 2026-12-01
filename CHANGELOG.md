# Changelog

Formato: una entrada por cambio relevante, con autor. El **cambio entre corrida 1 y corrida 2 de
los evals** debe quedar aquí explícito (qué se cambió, en qué agente, por qué).

## [Sin publicar]

### Defensa contra prompt injection (Iker, con Claude Code) — rama `iker/seguridad-inyecciones`
- `mexico_vivo/seguridad.py`: detección y neutralización de frases de inyección (es/en, ignora
  acentos y caracteres invisibles), registro en `salida/alertas_seguridad.jsonl`.
- `after_tool_callback` en Evaluador, Experto y Contactador (cubre herramientas MCP): tacha
  inyecciones, omite correos colados en texto sospechoso, agrega `_alerta_seguridad`.
- Estado entre agentes vía `InstructionProvider`: neutralizado y en `<datos_no_confiables>`; sólo
  el encabezado `DECISIÓN:` que escribe `registrar_decision` se conserva.
- RAG: fragmentos tachados al recuperarlos; `ingest.py` limpia y marca `sospechoso`.
- Carga de datos: `sanear_base()` limpia textos y reporta registros 🚩.
- Correo: `prevalidar_envio` (`before_tool_callback`) valida ANTES de pedir aprobación;
  `revisar_correo` bloquea enlaces/direcciones externas, cifras, datos internos, instrucciones y
  saltos de línea en el asunto; nombre de `.eml` saneado.
- Coordinador: rechaza saltarse aprobación, revelar instrucciones o enviar sin plan.
- `tests/test_seguridad.py` (29 pruebas) y `evals/red_team.py` (5 ataques con Gemini).
- `docs/seguridad.md` (modelo de amenaza y capas) y `docs/PENDIENTES.md` (datos faltantes y su
  organización, entregables).

### Bug encontrado en la primera prueba con Gemini en adk web (Iker, con Claude Code)
- **Síntoma:** el Experto aprobaba y llamaba `exit_loop` sin escribir texto, así que
  `state["revision_experto"]` quedaba vacío; el Contactador no recibía plan, inventaba uno
  completo y proponía correos inexistentes (`contacto@demo070081.edu.mx`). El humano lo rechazó.
- **Arreglo (en código, no sólo en el prompt):**
  - Experto: `exit_loop` + `output_key` → herramienta `registrar_decision(decision, auditoria)`,
    que escribe el estado y cierra el ciclo; valida que la auditoría esté completa y que un
    APROBADO nombre el program_id.
  - Contactador: `enviar_correo` se bloquea si el estado no trae un plan APROBADO que nombre ese
    municipio y ese programa. Instrucciones: no inventar plan ni tabla sin llamar sus herramientas;
    tras un rechazo, decir que no se envió.
- **Después:** mismo prompt → auditoría completa en el estado, `planear_proceso_contacto` con
  correos del directorio y aprobación pedida para `escuela070081@demo.example`.
- `verificar_entorno.py`: el chequeo de Gemini fallaba con "client has been closed".
- `scripts/demo_sin_llm.py`: demo del flujo completo sin Gemini (sobre copias temporales).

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
