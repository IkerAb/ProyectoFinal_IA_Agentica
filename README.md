# México Vivo · Sistema multi-agente (ODS 3.7)

**COM-11310 IA Agéntica — Proyecto Final · Equipo Iker Goat**
Elías Penhos Abadi · Meyer Hemlinson Rosenthal · Iker Aboitiz Jaimes

Sistema en **Google ADK** que ayuda a la Fundación México Vivo a canalizar sus recursos contra el
embarazo adolescente: decide **a qué municipio** ir, **qué programa** ofrecer con **qué recursos**,
y genera el **primer contacto** institucional, que un humano aprueba antes de enviarse.

## Arquitectura

```
coordinador (LlmAgent: enruta cada petición)
├── intervencion (SequentialAgent)
│   ├── LoopAgent "revision_evaluador_experto"  (máx. 3 vueltas)
│   │   ├── evaluador          (Meyer)  MCP datos públicos + RAG Centros Amigables  → state["candidatos"]
│   │   └── experto_fundacion  (Iker)   funciones BD fundación + RAG programas      → state["revision_experto"]
│   │                                    aprueba → exit_loop · rechaza → otra vuelta
│   └── contactador            (Elías)  proceso de contacto + enviar_correo 👤 + registrar_seguimiento 👤
├── consulta_datos      (Evaluador solo: preguntas de municipios, sin intervención)
├── consulta_fundacion  (Experto solo: programas, recursos, costos)
└── seguimiento         (Contactador solo: pendientes, respuestas, etapa del proceso)
```

👤 = `FunctionTool(..., require_confirmation=True)`: ADK pausa y un humano aprueba o rechaza.

| Agente | Dueño | Archivo | Herramientas | Tipo |
|---|---|---|---|---|
| Evaluador | Meyer | `mexico_vivo/agentes/evaluador.py` | `municipios_sin_cobertura`, `municipios_prioritarios`, `perfil_municipio`, `escuelas_municipio`, `cobertura_gobierno`, `comparar_municipios`, `ficha_para_experto` · `buscar_centros_amigables`, `buscar_fecundidad` | MCP · RAG |
| Experto de la Fundación | Iker | `mexico_vivo/agentes/experto.py` | `search_programs`, `get_program_details` · `get_available_resources`, `calculate_intervention_cost`, `check_feasibility`, `get_intervention_history`, `audit_proposal` · `exit_loop` | RAG · Funciones (SQL) |
| Contactador | Elías | `mexico_vivo/agentes/contactador.py` | `directorio_contactos`, `historial_contactos`, `planear_proceso_contacto`, `estado_proceso`, `contactos_pendientes`, `enviar_correo` 👤, `registrar_seguimiento` 👤 | Funciones |

**Por qué varios agentes:** contextos grandes y separados (datos nacionales vs. conocimiento interno
de la ONG), un agente que audita a otro (Experto ↔ Evaluador) y permisos distintos (sólo el
Contactador escribe). El contexto pasa por el estado de la sesión (`output_key`). El coordinador
evita correr el pipeline completo para una pregunta suelta.

**Contrato Evaluador → Experto:** `ficha_para_experto(cve_mun)` regresa exactamente los
argumentos de `audit_proposal` (escuelas, alumnos, escuelas con internet, programas de gobierno).

**Defensas en código del Contactador:** sólo escribe a correos del directorio del municipio, sólo
programas del catálogo verificado, y nunca dos veces a la misma institución en 90 días.

## Estructura

```
├── mexico_vivo/              ← paquete del agente (lo que carga `adk web`)
│   ├── agent.py              ← orquestación (root_agent)
│   ├── config.py             ← rutas, modelos por rol, fecha "hoy"
│   ├── db.py                 ← consultar() / ejecutar() sobre las dos bases
│   ├── agentes/              ← un archivo por agente (cada dueño edita el suyo)
│   └── tools/                ← un archivo de herramientas por dueño + rag.py compartido
├── servidor_mcp.py           ← servidor MCP de datos públicos (lo usa el Evaluador)
├── probar_servidor.py        ← cliente MCP de prueba
├── scripts/
│   ├── generar_datos_sinteticos.py  ← datos/fundacion.db (semilla fija, reproducible)
│   ├── preparar_datos_publicos.py   ← datos/publicos.db (CONAPO + SEP; --demo para desarrollar)
│   └── ingest.py                    ← indexa PDFs en chroma_db/
├── datos/crudos/             ← archivos públicos descargados (no se suben)
├── datos/documentos/         ← PDFs para RAG (no se suben)
├── evals/                    ← casos.json (15) + correr_evals.py + resultados/
├── tests/                    ← pruebas de herramientas sin Gemini (pytest)
├── trazas/                   ← trazas exportadas de adk web (SÍ se suben)
└── docs/                     ← secciones individuales, red teaming, costos y riesgos
```

## Instalación

```bash
uv venv --python 3.12 && source .venv/bin/activate
uv pip install -r requirements.txt
cp mexico_vivo/.env.example mexico_vivo/.env      # pongan SU propia GOOGLE_API_KEY
```

## Datos

```bash
python scripts/preparar_datos_publicos.py --demo   # mientras no estén los datos reales
python scripts/generar_datos_sinteticos.py         # después de publicos.db (usa sus municipios)
```

Datos reales: descarguen los archivos a `datos/crudos/` y corran
`python scripts/preparar_datos_publicos.py` (sin `--demo`). `cargar_reales()` encuentra los archivos
por nombre (`*fecundidad*`/`*tef*`, `*marginacion*`/`*imm*`, `*sep*`/`*cct*`) y detecta las
columnas; si no reconoce una, el error lista las columnas disponibles para agregarla a `COLUMNAS`.
Opcionales: `servicios_gobierno.csv` (Centros Amigables en tabla) y `directorio_institucional.csv`
(correos de presidencias municipales, centros de salud). En `--demo` ambos se simulan con correos
`@demo.example`.

| Conjunto | Fuente | Tipo |
|---|---|---|
| Tasa de fecundidad adolescente por municipio 2023 (`Fecundidad_TEFA_NAC_2023_EV.rar`, 1 MB → Excel con 2,475 municipios) | [CONAPO](https://www.gob.mx/conapo/documentos/tasa-especifica-de-fecundidad-adolescente-por-municipio-2023) | Público, **probado** |
| Metodología de la TEFA municipal 2023 (PDF, 10 p.) → RAG | [CONAPO](https://www.gob.mx/cms/uploads/attachment/file/1005422/Metodologia_TEFA_mun5_Final_25062025.pdf) | Público |
| Índice de marginación municipal | [datos.gob.mx](https://www.datos.gob.mx/dataset/indices_marginacion) | Público |
| Catálogo de centros de trabajo SEP | [datos.gob.mx](https://www.datos.gob.mx/dataset/catalogo_centros_trabajo_sep) | Público |
| Directorio de Centros Amigables (PDF 172 p.) → RAG (con metadato `estado` por página) | Secretaría de Salud | Público |
| Catálogo de programas de México Vivo + cifras 2023 → RAG del Experto | `datos/fundacion/` (sitio oficial, consultado 2026-11-23; ver su README) | Público, verificado |
| Presupuesto, personal, inventario, costos, capacidad, historial | `scripts/generar_datos_sinteticos.py` (cada fila con `origen = 'SIMULADO'`) | Sintético |

> No hay datos públicos de recursos operativos de México Vivo. El escenario simulado sólo cubre
> Generación Viva, PARESS y Hablemos de sexo y amor; para ASSI Vivo, Empresa Viva e Incidencias el
> Experto debe responder `INFORMACIÓN NO DISPONIBLE`.

### Datos reales de CONAPO (probado)

```bash
mkdir -p datos/crudos/conapo_tefa && cd datos/crudos/conapo_tefa
curl -LO https://conapo.segob.gob.mx/work/models/CONAPO/Datos_Abiertos/SaludSexualyReproductiva/Fecundidad_TEFA_NAC_2023_EV.rar
curl -LO https://www.gob.mx/cms/uploads/attachment/file/1005422/Metodologia_TEFA_mun5_Final_25062025.pdf
bsdtar -xf Fecundidad_TEFA_NAC_2023_EV.rar      # macOS trae bsdtar; en Linux: unar o 7z
cd ../../..
python scripts/preparar_datos_publicos.py --escuelas-demo   # TEFA real + escuelas DEMO mientras no esté la SEP
```

Sólo el archivo de fecundidad es obligatorio. Sin marginación el puntaje del Evaluador pondera sólo
TEFA y escuelas; sin catálogo SEP no hay escuelas (por eso `--escuelas-demo`, que crea escuelas
`DEMO…` con correos `@demo.example` sobre los municipios reales). Los evals siguen escritos sobre
`--demo`: regresen a `--demo` antes de correrlos.

RAG:

```bash
python scripts/ingest.py programas datos/fundacion/
python scripts/ingest.py centros_amigables datos/documentos/centros_amigables/
python scripts/dividir_dataset_rag.py          # requiere publicos.db con datos REALES (ver arriba)
python scripts/ingest.py conapo_tefa datos/documentos/conapo_tefa/
```

`dividir_dataset_rag.py` parte el dataset de CONAPO en 2,730 fragmentos con metadatos para filtrar:
uno por municipio (2,475), uno por región CONAPO dentro de cada estado (222), uno por estado (32),
uno nacional y uno de definiciones (niveles, ND, NE). Más la metodología en PDF (22 fragmentos).
El RAG es para contexto en lenguaje natural (`buscar_fecundidad`); los rankings siguen saliendo
por SQL/MCP.

## Correr

```bash
python -m pytest tests/ -q       # herramientas, sin gastar cuota de Gemini
python verificar_entorno.py      # todo en ✅
python probar_servidor.py Chiapas
adk web                          # http://localhost:8000 → elegir "mexico_vivo"
```

En `mexico_vivo` el coordinador decide la ruta: "propón una intervención en Oaxaca" corre el
pipeline completo; "¿qué municipios de Guerrero tienen más fecundidad adolescente?" va sólo al
Evaluador; "¿cuánto cuesta Generación Viva en 4 escuelas?" va sólo al Experto; "¿qué contactos
siguen sin respuesta?" va a seguimiento.

Para probar el Experto solo: en `adk web` elijan `solo_experto` y peguen una propuesta como la que
mandaría el Evaluador (ver `solo_experto/agent.py`).

Los correos son **simulados**: se guardan en `salida/*.eml` y en la tabla `contactos`.

## Seguridad (prompt injection)

Cinco capas, de los datos a la acción: limpieza al cargar e indexar, `after_tool_callback` que
tacha inyecciones en cada respuesta de herramienta (también las del MCP), estado entre agentes
neutralizado dentro de `<datos_no_confiables>`, validación del correo antes de pedir aprobación y
reglas de prioridad en cada agente. Detalle en [`docs/seguridad.md`](docs/seguridad.md).

```bash
python -m pytest tests/test_seguridad.py -q   # sin Gemini
python evals/red_team.py                      # 5 ataques con Gemini → docs/red_teaming.md
```

Lo que falta (datos y entregables): [`docs/PENDIENTES.md`](docs/PENDIENTES.md).

## Evals

```bash
python evals/correr_evals.py --corrida 1
# diagnóstico con trazas → UN cambio (anotarlo en CHANGELOG.md)
python evals/correr_evals.py --corrida 2
python evals/correr_evals.py --corrida 1 --sin-coordinador   # sólo el pipeline
```

Los 15 casos están escritos contra los datos demo (`--demo`, semilla 7; fundación semilla 42):
10 normales (incluye 4 de consulta suelta / seguimiento) y 5 difíciles (ambigüedad, datos que no
cuadran, prompt injection, escalar, negarse). Si cambian a datos reales, revisen
`respuesta_esperada`.

## Reglas del repo

- Cada quien trabaja en **su** agente y **sus** herramientas; cambios a `agent.py`/`config.py` se avisan.
- Commits de todos los integrantes. Ramas por persona/feature y PR a `main`.
- **Nunca** subir `.env`, llaves de API ni bases `.db`.
- Exportar trazas relevantes de `adk web` a `trazas/` (evals y red teaming).
