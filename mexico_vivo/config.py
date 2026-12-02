"""Configuración compartida: rutas, modelos y fábrica de modelos (Gemini o Claude).

Todos los agentes importan de aquí para no repetir configuración.

El modelo se elige en mexico_vivo/.env, sin tocar código:
  AGENT_MODEL=gemini-3.5-flash-lite      → Gemini (requiere GOOGLE_API_KEY)
  AGENT_MODEL=claude-haiku-5-5           → Claude (requiere ANTHROPIC_API_KEY)
  MODEL_EXPERTO=claude-sonnet-5-5        → sólo ese rol usa otro modelo
Cualquier nombre que empiece con "claude-" usa la API de Anthropic; lo demás usa Gemini.
"""

import os
from pathlib import Path

from dotenv import load_dotenv
from google.adk.models.base_llm import BaseLlm
from google.adk.models.google_llm import Gemini
from google.genai import types

AGENT_DIR = Path(__file__).resolve().parent
PROJECT_DIR = AGENT_DIR.parent
load_dotenv(AGENT_DIR / ".env")


def _ruta(var: str, default: str) -> Path:
    p = Path(os.getenv(var, default))
    return p if p.is_absolute() else PROJECT_DIR / p


FUNDACION_DB = _ruta("FUNDACION_DB", "datos/fundacion.db")
PUBLICOS_DB = _ruta("PUBLICOS_DB", "datos/publicos.db")
CHROMA_DIR = _ruta("CHROMA_DIR", "chroma_db")
FUNDACION_DOCS = PROJECT_DIR / "datos" / "fundacion"   # catálogo VERIFICADO de programas (RAG)
SALIDA_DIR = PROJECT_DIR / "salida"          # correos "enviados" (simulados)

# "Hoy" del sistema: fíjenlo para que los evals sean reproducibles.
FECHA_HOY = os.getenv("FECHA_HOY", "2026-11-23")

DEFAULT_MODEL = os.getenv("AGENT_MODEL", "gemini-3.5-flash-lite")


def _claude(nombre: str) -> BaseLlm:
    """Claude vía la API de Anthropic (lee ANTHROPIC_API_KEY del .env)."""
    try:
        from google.adk.models.anthropic_llm import AnthropicLlm
    except ImportError as e:   # falta el paquete `anthropic`
        raise ImportError("Para usar Claude instalen `anthropic` (está en requirements.txt): "
                          "uv pip install -r requirements.txt") from e

    class ClaudeSinMuestreo(AnthropicLlm):
        """Igual que AnthropicLlm, pero sin temperature/top_p/top_k.

        Todos los agentes comparten CONFIG_GENERACION (temperature=0.2, pensado para Gemini) y la
        API actual de Anthropic rechaza esos parámetros con un error 400. Se quitan aquí para no
        tocar los archivos de cada agente.
        """

        def _build_anthropic_kwargs(self, *args, **kwargs):
            datos = super()._build_anthropic_kwargs(*args, **kwargs)
            for k in ("temperature", "top_p", "top_k"):
                datos.pop(k, None)
            return datos

    return ClaudeSinMuestreo(model=nombre)


def modelo(rol: str) -> BaseLlm:
    """Modelo para un rol (coordinador, evaluador, experto, contactador).

    Usa MODEL_<ROL> si existe, si no AGENT_MODEL. "claude-…" → Anthropic; lo demás → Gemini.
    """
    nombre = os.getenv(f"MODEL_{rol.upper()}", DEFAULT_MODEL)
    if nombre.startswith("claude-"):
        return _claude(nombre)
    return Gemini(
        model=nombre,
        # 429 = cuota por minuto, 503 = saturado → esperar y reintentar
        retry_options=types.HttpRetryOptions(
            attempts=4, initial_delay=10, max_delay=60, http_status_codes=[429, 503]
        ),
    )


CONFIG_GENERACION = types.GenerateContentConfig(temperature=0.2)   # Claude la ignora (ver _claude)
