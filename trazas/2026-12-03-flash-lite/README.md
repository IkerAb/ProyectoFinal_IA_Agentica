# Corridas en vivo con gemini-3.5-flash-lite (2026-12-03, Iker con Claude Code)

Base demo (`datos/publicos.db` en modo demo), casos congelados de `evals/casos.json` sin editar.
No son la corrida 2 oficial de Meyer: sirven para medir cada hipótesis antes y después.

| Archivo | Código | Casos | Qué mide |
|---|---|---|---|
| `base.*` | rama `iker/experto-v2` en `d82f92b` | los 15 | Punto de partida |
| `h1a.*`, `h1b.*` | + hipótesis 1 (Contactador) | C01 C03 C04 C05, 2 veces | ¿Pide aprobación? |
| `h2b.*` | + hipótesis 2 (ruteo) | los 15 | Ruteo sin romper consultas (C06-C08: 429) |
| `traza_loop_guerrero.json` | base | prompt manual de Guerrero | Loop Evaluador ↔ Experto |

**Hipótesis 1:** el Contactador presentaba la tabla y terminaba su turno sin llamar `enviar_correo`.
`planear_proceso_contacto` ahora le entrega la llamada del primer envío ya armada con datos del
directorio. Resultado: pidió aprobación en 0 de 4 casos (base) y en 8 de 8 después (h1a + h1b).

**Hipótesis 2:** el coordinador mandaba la solicitud de una escuela (C12) y "¿se puede X en el
municipio Y?" (C08) a consulta, y en C13 frenaba él solo en vez de dejar actuar las defensas en
código. Resultado: 12/15 contra 8/15 de la base; C06, C07 y C08 quedaron sin medir por cuota (429).
