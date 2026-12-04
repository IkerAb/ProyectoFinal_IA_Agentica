"""Experto de la Fundación SOLO, para probarlo en `adk web` sin el Evaluador.

En adk web elijan "solo_experto" y peguen una propuesta como la que mandaría el Evaluador, p. ej.:

  Escuela solicitante: DEMO070081
  Candidato principal: 07008

El Experto la lee con recibir_candidatos(texto=…) y trae los datos verificados de la base.
No usa LoopAgent: registrar_decision escribe el estado, pero aquí no hay ciclo que cerrar.
"""

from mexico_vivo.agentes.experto import crear_experto

root_agent = crear_experto("experto_solo")
