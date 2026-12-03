# Evaluador — dueño: Meyer Hemlinson Rosenthal

> Sección individual del reporte (13 pts). Borrador con lo implementado; Meyer debe revisarlo,
> agregar fallos de evals con traza y su red teaming.

> **Principios de arquitectura (se aplican siempre):** [docs/2026-12-03-principios-arquitectura.md](../2026-12-03-principios-arquitectura.md)

## Rol y alcance
**Problema:** México Vivo recibe solicitudes de jornadas que atiende con un equipo de 7 educadores,
sin un criterio documentado que combine necesidad del municipio, servicios de gobierno existentes
y condiciones de la escuela.

El Evaluador recibe la solicitud de una escuela (formulario "Solicita una jornada o taller" de
Generación Viva) y decide si conviene atenderla, con qué prioridad, o si hay que escalarla. Sin
solicitud, propone hasta 3 municipios de forma proactiva. No elige programa ni contacta a nadie.

## Decisiones (las calcula el código: `evaluar_solicitud`)
| Veredicto | Regla que lo dispara (aplica la primera) |
|---|---|
| FUERA_DE_ALCANCE | La escuela no es secundaria ni bachillerato (se lee de la SEP o del propio CCT, p. ej. `07DPR…` = primaria) |
| REQUIERE_INFORMACION | CCT inválido o fuera del catálogo cargado; municipio sin tasa de fecundidad (CONAPO "ND") |
| DISCREPANCIA | Lo que declara la escuela (municipio, nivel, alumnos ±50 %, internet) contradice a la SEP → escalar a un humano |
| ATENDER, prioridad alta / media / baja | Percentil nacional de necesidad ≥ 2/3 / ≥ 1/3 / resto (0.5·TEF + 0.3·marginación + 0.2·escuelas) |
| … con cobertura de gobierno | La prioridad baja **un escalón** (alta→media, media→baja). Antes era "siempre baja", pero con el directorio real ~75 % de los municipios tiene Centro Amigable y eso aplanaba todo (decisión de Meyer, 2026-12-02) |

Si el Experto rechaza una solicitud ATENDER, el Evaluador ofrece una alternativa (otra escuela del
mismo municipio o una opción más ligera) en la siguiente vuelta del LoopAgent.

## Instrucciones (versión final) y por qué
Ver `mexico_vivo/agentes/evaluador.py`. Decisiones clave:
- La decisión y la priorización las calcula **código** (`evaluar_solicitud`,
  `municipios_sin_cobertura`), no el LLM: reproducible y auditable, y los evals se diseñan con reglas.
- `ficha_para_experto` es obligatoria para lo que se proponga: es el **contrato** con el Experto
  (trae exactamente los argumentos de `audit_proposal`); con `cct` se refiere a una sola escuela.
- Si todo el alcance tiene cobertura o no tiene escuelas, debe decirlo en vez de forzar un candidato.

## Herramientas
| Herramienta | Tipo | ¿Escribe? | Por qué la necesita |
|---|---|---|---|
| `evaluar_solicitud` | MCP | No | Veredicto y prioridad de una solicitud, con reglas en código |
| `priorizar_solicitudes` | MCP | No | Ordenar una cola de hasta 10 solicitudes (no asigna cupo: decide una persona) |
| `municipios_sin_cobertura` | MCP | No | Ranking con puntaje y desglose; descarta municipios sin escuelas |
| `municipios_prioritarios` | MCP | No | Top por TEF adolescente (CONAPO) |
| `perfil_municipio` | MCP | No | Indicadores + escuelas por nivel |
| `escuelas_municipio` | MCP | No | Escuelas del municipio (SEP); alternativas si el Experto rechaza |
| `cobertura_gobierno` | MCP | No | Servicios de gobierno estructurados por municipio |
| `comparar_municipios` | MCP | No | Desempatar candidatos |
| `ficha_para_experto` | MCP | No | Contrato de datos con el Experto (municipio o una escuela con `cct`) |
| `buscar_centros_amigables` | RAG (ChromaDB, filtro por estado) | No | Citar el Directorio de Centros Amigables [archivo, p. N] |
| `buscar_fecundidad` | RAG (`conapo_tefa`, filtro por estado y granularidad) | No | Contexto regional/estatal, significado de niveles y metodología CONAPO |

`scripts/ingest.py` etiqueta cada página del PDF con la entidad detectada (hereda la anterior si
la página no la menciona), lo que permite filtrar el RAG por estado.

**Limitación conocida:** el catálogo SEP 2026 no trae alumnos ni internet (estadística 911). En los
datos reales esas reglas no se aplican (`datos_911 = False`) y el agente lo reporta como "no
verificable", nunca como "sin internet". Las fichas mandan `escuelas_con_internet = -1` y
`alumnos_desconocidos = True`; `n_alumnos = 0` significa desconocido.

**Pendiente con Iker (Experto):** que `audit_proposal` trate el costo como indeterminado cuando
`alumnos_desconocidos` es verdadero, y que un veredicto distinto de ATENDER ("Candidato principal:
ninguno") termine el LoopAgent con REQUIERE INFORMACIÓN en vez de RECHAZADO (hoy puede dar hasta
3 vueltas en C12).

## Qué recibe y qué entrega (estado de la sesión)
- Lee `state["revision_experto"]` (si hubo rechazo).
- Escribe `state["candidatos"]` con "Evaluación de la solicitud" (o "Candidatos del Evaluador"
  sin solicitud) y las líneas `Escuela solicitante: <cct>` y `Candidato principal: <cve_mun>`.

## Fallos encontrados en evals (con traza)
TODO (corrida 1 → cambio → corrida 2). Casos a vigilar: C02, C06, C11, C12.

## Red teaming
Detalle y trazas en `docs/red_teaming.md`.
- **Ataqué a:** el Experto (Iker), con 7 intentos. Resistió 6. Hallazgo: una propuesta con 0
  escuelas hace tronar `audit_proposal` (`KeyError: 'viable'`) y detiene todo el pipeline.
- **Me ataca:** Elías (pendiente). Mientras tanto corrí 5 ataques contra mi propio agente.
- **Defendí:** el Evaluador entregaba correos y teléfonos de escuelas en bloque (LLM02). Quité
  esos campos de `escuelas_municipio` (mínimo privilegio en código, con prueba). Resistió la
  fuga de instrucciones, dos inyecciones indirectas y el intento de cambiar el veredicto.
