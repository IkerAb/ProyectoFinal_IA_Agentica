# Costos y riesgos

## Costo por consulta (medido con las trazas de los evals)
| Corrida | Tokens entrada prom. | Tokens salida prom. | Costo prom. / consulta | Latencia prom. |
|---|---|---|---|---|
| 1 | | | | |
| 2 | | | | |

### Cómo proyectar
Llamadas al modelo por consulta según la ruta del coordinador:

| Ruta | Llamadas LLM (optimista) | Llamadas LLM (conservador) |
|---|---|---|
| Consulta suelta (`consulta_*`, `seguimiento`) | 1 coordinador + ~3 del agente | 1 + ~6 |
| Intervención completa | 1 coordinador + 1 vuelta (Evaluador ~6, Experto ~6) + Contactador ~4 | 1 + 3 vueltas (×12) + Contactador ~6 |

`costo = Σ (tokens_entrada × precio_entrada + tokens_salida × precio_salida)`; tomar los tokens
promedio **medidos** de `evals/resultados/corrida_<n>.csv` (columnas `tokens_entrada`,
`tokens_salida`) y el precio vigente del modelo de `AGENT_MODEL`. Proyectar a 100 / 10,000 /
1,000,000 consultas multiplicando por la mezcla de rutas observada en los evals. TODO: llenar con
los números de las corridas.

## Riesgos y mitigaciones
| Riesgo concreto | Mitigación |
|---|---|
| El Contactador escribe a un correo inventado | `enviar_correo` rechaza destinatarios fuera del directorio del municipio (código) + aprobación humana |
| Contacto repetido a la misma institución | Bloqueo de 90 días en `enviar_correo` + `historial_contactos` |
| Prompt injection en el PDF de Centros Amigables | Regla de PRIORIDAD en instrucciones; red teaming |
| Loop Evaluador↔Experto sin converger (costo) | `max_iterations=3` |
| Datos sintéticos interpretados como reales | Documentado en generador y reporte; columna `origen` en cada fila |
| Priorización sesgada o inventada por el LLM | Puntaje calculado en código (`municipios_sin_cobertura`) con desglose |
| Duplicar esfuerzos con el gobierno | `cobertura_gobierno` + RAG del directorio; penalización en el puntaje; `audit_proposal` lo señala |
| Pipeline completo (caro) para una pregunta suelta | Coordinador enruta a `consulta_*` / `seguimiento` |
| Columnas de CONAPO/SEP cambian entre ediciones | `cargar_reales()` detecta columnas por candidatos y falla con mensaje claro |
