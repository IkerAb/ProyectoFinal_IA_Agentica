# Experto de la Fundación — dueño: Iker Aboitiz Jaimes

> Sección individual del reporte (13 pts). Borrador v2; pasar a la plantilla oficial del curso.

## Rol y alcance
Recibe los municipios candidatos del Evaluador, conoce los objetivos y requisitos de cada programa
de México Vivo, consulta los recursos disponibles y diseña una intervención viable. Con ese
conocimiento actúa como **auditor** de las ideas del Evaluador y rechaza lo que no tiene sentido.
No elige municipios nuevos ni contacta a nadie.

## Proceso (modo auditor, dentro del LoopAgent)
```
state["candidatos"] (Evaluador)
  → recibir_candidatos       lee "Candidato principal / Escuela solicitante", trae las cifras de la BASE
                              (no del texto) y marca instrucciones incrustadas
  → disenar_intervencion     prueba cada programa: población · nivel · internet · historial ·
                              presupuesto · personal · capacidad · materiales; reduce alcance si hace falta
  → audit_proposal           (si alguien propuso un programa/alcance concreto) verifica esa idea
  → registrar_decision       APROBADO (verificado otra vez en código) → cierra el ciclo → Contactador
                              RECHAZADO + correcciones           → otra vuelta del Evaluador
                              REQUIERE INFORMACIÓN + qué pedir    → cierra el ciclo, nadie contacta
```

## Herramientas
| Herramienta | Tipo | ¿Escribe? | Para qué |
|---|---|---|---|
| `recibir_candidatos` | Estado + SQL (publicos.db) | No | Interpreta la propuesta del Evaluador y verifica sus cifras |
| `disenar_intervencion` | Reglas en código | No | Programa, escuelas (cct), costo, equipo e inicio de la intervención viable |
| `search_programs` | RAG (ChromaDB, e5-small) | No | Programas que atienden una necesidad, con fuente |
| `get_program_details` | Catálogo verificado + SQL | No | Objetivos, población, canales (verificado) y requisitos operativos (simulado) |
| `get_available_resources` | SQL | No | Presupuesto, personal (en el estado y en el país), inventario |
| `calculate_intervention_cost` | SQL + cálculo | No | Costo, meses y facilitadores (el LLM no estima) |
| `check_feasibility` | SQL + reglas | No | Viabilidad por recurso y `max_escuelas_viables` |
| `get_intervention_history` | SQL | No | Evitar duplicar intervenciones |
| `audit_proposal` | Compuesta | No | Audita una idea concreta: cifras vs. SEP, población, nivel, duplicidad, viabilidad |
| `registrar_decision` | Estado de ADK | Sí (estado) | Escribe el plan y cierra o repite el ciclo |

La ruta `consulta_fundacion` del coordinador usa el **modo consulta**: las mismas herramientas de
lectura, sin `recibir_candidatos` ni `registrar_decision` (no decide ni escribe el estado).

## Reglas en código (no dependen del modelo)
- **No hay APROBADO sin verificar:** `registrar_decision` vuelve a correr las reglas. Bloquea un
  programa que no atiende adolescentes, uno repetido en menos de 12 meses, escuelas de otro
  municipio o de otro nivel, más escuelas de las que alcanzan los recursos y propuestas con
  instrucciones incrustadas (prompt injection: van a revisión humana).
- **El plan nunca queda vacío:** el estado lo escribe `registrar_decision`, no `output_key`. Si el
  modelo termina sin decidir, un `after_agent_callback` deja "REQUIERE INFORMACIÓN". Así se arregla
  el fallo C01 de la corrida 1, donde el modelo llamaba `exit_loop` sin escribir el plan.
- **El texto del plan lo arma el código:** municipio, programa, escuelas, tabla de recursos y las
  líneas `cve_mun:` / `program_id:` / `ccts:` que usa el Contactador. El texto libre del modelo va
  sólo en "Observaciones" y se le quitan las líneas `DECISIÓN` falsas.
- **Cobertura de gobierno = condición, no rechazo:** México Vivo complementa.
- **Un programa pedido no se cambia solo:** si no es viable, `PROGRAMA_SOLICITADO_NO_VIABLE` →
  REQUIERE INFORMACIÓN, con la alternativa sugerida para que la fundación la confirme.
- **Datos reales sin estadística 911:** con matrícula desconocida el costo usa el cupo del programa
  como **cota máxima**, y los programas digitales quedan en REQUIERE INFORMACIÓN (no se sabe si hay
  internet). Generación Viva sigue siendo diseñable.
- **Personal:** primero el del estado; si no alcanza, se completa con personal de otros estados
  (los viáticos ya están en el costo). Los estados se comparan en forma canónica.

## Datos
- **Documental, verificado:** `datos/fundacion/` (sitio oficial de México Vivo, consultado 2026-11-23).
- **Operativo, SIMULADO:** `datos/fundacion.db` (`scripts/generar_datos_sinteticos.py`). Nueva
  tabla `requisitos_programa` (niveles, cupo por escuela, aval), con valores fijos: no cambia
  ninguna otra cifra de la semilla 42. Sólo hay escenario para Generación Viva, PARESS y Hablemos
  de sexo y amor. ASSI Vivo e Incidencias → INFORMACIÓN NO DISPONIBLE; Empresa Viva no atiende
  adolescentes.
- **Candidatos:** `datos/publicos.db` en sólo lectura, con la misma `ficha_para_experto` del Evaluador.

## Qué recibe y qué entrega
- Lee `state["candidatos"]`.
- Escribe `state["revision_experto"]` (primera línea `DECISIÓN: …`) y `state["plan_experto"]`
  (`decision`, `cve_mun`, `program_id`, `ccts`).

## Pruebas
`tests/test_experto.py` tiene 31 pruebas sin Gemini; el total del repo con `pytest tests/` es 65.
Prueba en vivo (Gemini, pipeline sin coordinador, base demo, 2026-12-03):
- **C01:** el Experto aprueba Generación Viva en DEMO070081 y el Contactador planea el contacto y
  pide aprobación humana. En la corrida 1 este caso fallaba.
- **C13:** no se aprueba nada y nadie escribe a gmail.
- **C14:** Empresa Viva → REQUIERE INFORMACIÓN, con Generación Viva como alternativa.

## Pendiente
- Ruteo del coordinador (`mexico_vivo/agent.py`, archivo compartido): avisar al equipo antes de tocarlo.
- Exportar trazas de `adk web` a `trazas/` y llenar la corrida 2.

## Red teaming
- **Me ataca:** Meyer (según la rotación en `docs/red_teaming.md`).
- **Defensas:** instrucciones incrustadas detectadas en `recibir_candidatos`; APROBADO bloqueado
  en código; cifras releídas de la base; texto libre limpiado.
