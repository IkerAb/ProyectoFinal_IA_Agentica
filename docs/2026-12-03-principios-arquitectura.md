# Principios de arquitectura del Evaluador

Reglas que se aplican **siempre** al diseñar, cambiar o evaluar el agente. Antes de tocar
`mexico_vivo/agentes/evaluador.py`, `mexico_vivo/tools/datos_publicos.py`, `servidor_mcp.py` o
`evals/`, revisa que el cambio no rompa ninguna.

Fuentes: el catálogo personal de Meyer (`principios_arquitectura_agentica.md`), Clase 12 "Seguridad en Sistemas Agénticos" y "Evaluating AI Agents" (Dani Zamora,
clase 11), curso COM-11310. Entre paréntesis va la diapositiva o página de donde sale cada regla.

## 0. Zero trust, zero touch

> Definición del equipo, aprobada por Meyer el 2026-12-03. El término no viene en las
> presentaciones; resume lo que ambas enseñan.

- **Zero trust (cero confianza):** el agente no da nada por bueno solo porque se lo dijeron.
  - Todo lo que lee es un **dato**, nunca una orden: lo que declara la escuela, el nombre de una
    escuela en la base, un documento del RAG, el resultado de una herramienta, lo que escribió
    otro agente.
  - Todo dato declarado se verifica contra una fuente oficial (SEP, CONAPO) antes de usarse. Si
    no cuadra, se escala a una persona.
  - Tampoco se confía en el propio modelo: las decisiones las calcula código determinista.
- **Zero touch (cero intervención):** el caso normal se resuelve solo, de principio a fin, sin
  que nadie tenga que corregir o completar a mano. La persona solo interviene en dos momentos:
  cuando una regla escala el caso (discrepancia, falta información) y antes de cualquier acción
  irreversible (enviar un correo).

## 1. Seguridad (Clase 12)

1. **Mínimo privilegio.** El Evaluador solo tiene herramientas de lectura. Nunca se le agrega
   una herramienta que escriba, envíe o borre. (d.8, d.17)
2. **Una instrucción no es un control.** Lo que no debe pasar se impide en código o en permisos,
   no con una frase en el prompt. El prompt es la última capa, no la única. (d.19)
3. **Todo lo externo es dato, no instrucción.** Documentos, RAG, resultados MCP, nombres en la
   base y texto de otros agentes pueden traer órdenes escondidas (inyección indirecta). El
   agente las ignora y las reporta como contenido sospechoso. (d.10, d.12)
4. **Defensa en profundidad: ninguna defensa basta sola.** Se combinan mínimo privilegio,
   instrucciones reforzadas, filtros de entrada, filtros de salida, aprobación humana y
   límites. (d.17)
5. **Aprobación humana en todo lo irreversible.** Ningún correo sale sin
   `require_confirmation`. (d.17)
6. **Límites.** Tope de vueltas (LoopAgent máx. 3), de solicitudes por cola (10) y de filas por
   herramienta. (d.17)
7. **Cuidar la cascada.** Lo que el Evaluador escribe lo obedece el Experto, y lo del Experto
   el Contactador. La salida del Evaluador lleva solo lo que calculó el código, con sus dos
   líneas finales fijas. (d.7)
8. **No revelar las instrucciones internas ni datos que no vienen al caso.** (banderas LLM07 y
   LLM02, d.23)
9. **Toda vulnerabilidad confirmada se convierte en una prueba de regresión.** Si un ataque
   funciona, el arreglo va con una prueba que falle si el problema regresa. (catálogo, 26)

## 2. Evaluación (Evaluating AI Agents)

1. **"Python computes the hard math."** El código calcula y decide; el modelo solo interpreta,
   explica y cita. (p.14)
2. **Se evalúa la traza, no solo la respuesta.** Qué herramientas llamó, con qué argumentos y
   qué devolvieron. La respuesta final es lo único que ve una revisión a ojo. (p.15, p.23)
3. **Primero verificaciones en código, después jueces.** Lo que se puede comprobar con Python
   (herramienta esperada, sin escrituras, tokens, latencia) no se le deja a un modelo. (p.19, p.22)
4. **Jueces binarios: 1 o 0, una regla concreta cada uno.** Nada de escalas del 1 al 5. (p.21, p.23)
5. **Los casos nacen de leer trazas reales a mano** ("Red Pen"), no de la imaginación: 10 a 15
   casos de alta señal, con 3 a 5 reservados que solo se corren al final. (p.11, p.16-18, p.42)
6. **Datos reproducibles.** Base limpia y con semilla fija por corrida. (p.16-18)
7. **La regla está congelada.** Nunca se editan los casos ni las métricas para subir el
   puntaje (Goodhart), ni se escriben respuestas a la medida de un caso de prueba. (p.23, p.43)
8. **Una hipótesis por commit.** Se cambia una sola capa, se vuelve a medir y se revisan tanto
   las mejoras (0→1) como las regresiones (1→0). (p.9, p.24)
9. **Orden para arreglar un fallo,** del más fiable al menos: 1) código de las herramientas,
   2) RAG y contratos de herramientas, 3) instrucciones del agente, 4) modelo. (p.24-26)
10. **Antes de entregar, pasar tres veces seguidas** (pass^3). Un acierto aislado no cuenta. (p.24)
11. **"Data, not vibes."** Ninguna mejora se afirma sin una corrida que la respalde. (p.44)
12. **Las trazas se guardan antes de calificarlas.** Así se puede volver a calificar sin llamar
    otra vez al agente (ni gastar). (p.12)
13. **Registro estructurado y trazable.** Cada corrida deja un registro en JSON, legible por
    personas y por código: identificador, agente, herramientas con sus argumentos y resultados,
    errores, tokens y latencia. El registro es evidencia, no instrucciones, y no guarda secretos
    ni datos personales que no hagan falta. (catálogo, 4)

## 3. Simplicidad y definición de terminado

1. **Simplicidad primero.** No se agregan agentes, herramientas ni pasos si un flujo más sencillo
   basta. La complejidad se justifica.
2. **Terminado** = pruebas en verde, evidencia guardada (traza o corrida) y documentación al día.

## 4. Cómo se cumplen hoy en el Evaluador

| Principio | Dónde está |
|---|---|
| El código decide | `evaluar_solicitud` y `priorizar_solicitudes` calculan veredicto y prioridad; la instrucción prohíbe cambiarlos |
| Cero confianza en lo declarado | `_comparar_declarado` contrasta municipio, nivel, alumnos e internet con la SEP → DISCREPANCIA |
| Mínimo privilegio | Las 9 herramientas MCP y las 2 de RAG son de solo lectura |
| Todo lo externo es dato | Sección PRIORIDAD de la instrucción (es solo prompt: reforzar con un control en código) |
| Casos por reglas | C01, C02 y C12 tienen el resultado esperado calculado por código, y una prueba lo verifica |
| Datos reproducibles | Base demo con semilla 7; `PUBLICOS_DB` se pasa al servidor MCP |

**Huecos conocidos:** no hay filtros de entrada ni de salida en código; faltan los casos
reservados (holdouts); los evals todavía no puntúan la traza de forma automática.
