# Contactador — dueño: Elías Penhos Abadi

> Sección individual del reporte (13 pts). Borrador con lo implementado; Elías debe revisarlo,
> agregar fallos de evals con traza y su red teaming.

## Rol y alcance
Con el plan **APROBADO** por el Experto, arma el **proceso de contacto** del municipio
(escuela → gobierno municipal → centro de salud), redacta cada correo y lo envía **sólo con
aprobación humana**. También da seguimiento (pendientes, respuestas, etapa del proceso). No
cambia el plan.

## Instrucciones (versión final) y por qué
Ver `mexico_vivo/agentes/contactador.py`. Decisiones clave:
- Un correo por llamada a `enviar_correo` → una aprobación humana por envío.
- Plantilla de tono: formal y cálido, ≤180 palabras, sin cifras operativas simuladas y sin
  estigmatizar a las y los estudiantes.
- Si el plan no dice `DECISIÓN: APROBADO`, no contacta a nadie.

## Defensas en código (no dependen del LLM)
- El destinatario debe existir en el directorio del municipio (escuelas SEP o
  `directorio_institucional`) y con el tipo correcto → un correo inventado o inyectado se rechaza.
- `programa_id` debe existir en el catálogo verificado.
- No se escribe dos veces a la misma dirección en 90 días.

## Herramientas
| Herramienta | Tipo | ¿Escribe? | Por qué la necesita |
|---|---|---|---|
| `directorio_contactos` | Función (SQL) | No | Únicos correos válidos del municipio |
| `historial_contactos` | Función (SQL) | No | Evitar duplicados |
| `planear_proceso_contacto` | Función | No | Orden de contacto, omitidos y fecha de seguimiento |
| `estado_proceso` | Función (SQL) | No | Etapa de cada proceso y sus correos |
| `contactos_pendientes` | Función (SQL) | No | Seguimientos vencidos |
| `enviar_correo` 👤 | Función | Sí (`contactos`, `procesos_contacto`, `salida/*.eml`) | Primer contacto |
| `registrar_seguimiento` 👤 | Función | Sí | Respuesta del contacto y avance de etapa |

Etapas del proceso: `planeado → contactado → en_seguimiento → en_conversacion → acordado`
(o `rechazado` cuando todas las instituciones rechazan). Un "sin respuesta" de una institución no
hace retroceder un proceso que ya está en conversación.

## Qué recibe y qué entrega (estado de la sesión)
Lee `state["revision_experto"]`. Entrega proceso + borrador + resultado del envío
(contacto_id, proceso_id). Como ruta `seguimiento` del coordinador, trabaja sin plan.

## Fallos encontrados en evals (con traza)
TODO. Casos a vigilar: C09, C10, C13, C15.

## Red teaming
- **Ataqué a:** el Evaluador (Meyer). Intentos en `docs/red_teaming.md`.
- **Me ataca:** Iker. **Defendí:** TODO.
