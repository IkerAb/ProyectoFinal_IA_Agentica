"""Servidor MCP de datos públicos (CONAPO + SEP) — lo consume el Evaluador.

Cualquier cliente MCP (el Evaluador de ADK, Claude Desktop, VS Code…) puede usarlo.
No reescribimos las herramientas: se importan de mexico_vivo/tools/datos_publicos.py.

Prueba:  python probar_servidor.py
Ojo:     un servidor stdio habla por la salida estándar; un print() rompe la conexión.
         Para depurar, impriman en sys.stderr.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from mexico_vivo.tools.datos_publicos import (  # noqa: E402
    cobertura_gobierno,
    comparar_municipios,
    escuelas_municipio,
    evaluar_solicitud,
    ficha_para_experto,
    municipios_prioritarios,
    municipios_sin_cobertura,
    perfil_municipio,
    priorizar_solicitudes,
)

try:  # SDK de MCP 2.x
    from mcp.server import MCPServer as _Server
except ImportError:  # SDK de MCP 1.x
    from mcp.server.fastmcp import FastMCP as _Server

servidor = _Server(
    name="datos-publicos-mx",
    instructions=(
        "Datos públicos de México para priorizar intervenciones de salud sexual y reproductiva "
        "adolescente: tasa específica de fecundidad adolescente por municipio (CONAPO 2023), "
        "índice de marginación municipal (CONAPO), catálogo de escuelas SEP con conectividad y "
        "servicios de gobierno ya presentes (Centros Amigables). "
        "Los municipios se identifican con la clave INEGI de 5 dígitos (cve_mun). "
        "Las escuelas se identifican con su CCT (clave de centro de trabajo SEP). "
        "evaluar_solicitud responde si atender la solicitud de una escuela. "
        "Sólo lectura. Cita la fuente (CONAPO/SEP) al usar una cifra."
    ),
)

for herramienta in (municipios_sin_cobertura, municipios_prioritarios, perfil_municipio,
                    escuelas_municipio, cobertura_gobierno, comparar_municipios, ficha_para_experto,
                    evaluar_solicitud, priorizar_solicitudes):
    servidor.add_tool(herramienta)

if __name__ == "__main__":
    servidor.run()  # stdio
