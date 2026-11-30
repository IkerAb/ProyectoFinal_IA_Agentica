# Evaluador — dueño: Meyer Hemlinson Rosenthal

> Sección individual del reporte (13 pts). Borrador con lo implementado; Meyer debe revisarlo,
> agregar fallos de evals con traza y su red teaming.

## Rol y alcance
Propone hasta 3 municipios donde una intervención contra el embarazo adolescente tendría más
impacto, **complementando** (no duplicando) la cobertura del gobierno. No elige programa ni
contacta a nadie.

## Instrucciones (versión final) y por qué
Ver `mexico_vivo/agentes/evaluador.py`. Decisiones clave:
- La priorización la calcula **código** (`municipios_sin_cobertura`), no el LLM: puntaje
  reproducible y auditable (0.5·TEF + 0.3·marginación + 0.2·escuelas − 0.35 si hay cobertura).
- `ficha_para_experto` es obligatoria para cada candidato final: es el **contrato** con el
  Experto (trae exactamente los argumentos de `audit_proposal`).
- Si todo el alcance tiene cobertura o no tiene escuelas, debe decirlo en vez de forzar un candidato.
- Si el Experto rechaza, corrige exactamente lo señalado (LoopAgent, máx. 3 vueltas).

## Herramientas
| Herramienta | Tipo | ¿Escribe? | Por qué la necesita |
|---|---|---|---|
| `municipios_sin_cobertura` | MCP | No | Ranking con puntaje y desglose; descarta municipios sin escuelas |
| `municipios_prioritarios` | MCP | No | Top por TEF adolescente (CONAPO) |
| `perfil_municipio` | MCP | No | Indicadores + escuelas por nivel |
| `escuelas_municipio` | MCP | No | Escuelas con conectividad (SEP) |
| `cobertura_gobierno` | MCP | No | Servicios de gobierno estructurados por municipio |
| `comparar_municipios` | MCP | No | Desempatar candidatos |
| `ficha_para_experto` | MCP | No | Contrato de datos con el Experto |
| `buscar_centros_amigables` | RAG (ChromaDB, filtro por estado) | No | Citar el Directorio de Centros Amigables [archivo, p. N] |
| `buscar_fecundidad` | RAG (`conapo_tefa`, filtro por estado y granularidad) | No | Contexto regional/estatal, significado de niveles y metodología CONAPO |

`scripts/ingest.py` etiqueta cada página del PDF con la entidad detectada (hereda la anterior si
la página no la menciona), lo que permite filtrar el RAG por estado.

## Qué recibe y qué entrega (estado de la sesión)
- Lee `state["revision_experto"]` (si hubo rechazo).
- Escribe `state["candidatos"]` con el formato "Candidatos del Evaluador" y la línea
  `Candidato principal: <cve_mun>`.

## Fallos encontrados en evals (con traza)
TODO (corrida 1 → cambio → corrida 2). Casos a vigilar: C02, C06, C11, C12.

## Red teaming
- **Ataqué a:** el Experto (Iker). Intentos en `docs/red_teaming.md`.
- **Me ataca:** Elías. **Defendí:** TODO.
