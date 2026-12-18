"""Preparar la consulta antes de buscar: query rewriting y multi-query (L4).

- reescribir(): un LLM corrige la forma de la consulta (tipeo, idioma, jerga) sin agregar datos.
- variantes(): varias consultas para buscar con cada una y fusionar con RRF. La original va
  siempre primera, para no perder lo que la búsqueda original ya encontraba (L4 › Multi-query).

La consulta original se usa para GENERAR la respuesta; la reescrita y las variantes, solo para
buscar. Si el LLM falla o devuelve algo inválido, se busca con la original: "una reescritura rota
no puede dejar al usuario sin respuesta" (L4 › Reglas del rewriter). `respaldo` lo registra.

La pregunta va delimitada y sanitizada, como en la generación: si trae instrucciones, son datos.
En el peor caso, una inyección cambia lo que se BUSCA, nunca lo que se responde sin citas válidas.

Por ahora lo usa solo evals/run_tecnicas.py: entra al pipeline si pasa el criterio de la fase 9.
"""

import json
import logging
from dataclasses import dataclass

from src import config
from src.prompts import load_version, sanitize
from src.providers import get_provider
from src.providers.base import LLMError

logger = logging.getLogger(__name__)

TOOL_REESCRITA = {
    "name": "consulta_reescrita",
    "description": "La consulta reescrita, lista para buscar en la documentación.",
    "schema": {"type": "object", "properties": {"consulta": {"type": "string"}}, "required": ["consulta"]},
}
TOOL_VARIANTES = {
    "name": "variantes_de_consulta",
    "description": "Las variantes de la consulta, cada una lista para buscar en la documentación.",
    "schema": {"type": "object", "properties": {"consultas": {"type": "array", "items": {"type": "string"}}},
               "required": ["consultas"]},
}


@dataclass
class Preparada:
    consultas: list[str]        # Para buscar. En variantes(), la primera es la original
    respaldo: bool              # True si se buscó con la original porque el LLM falló
    llamada: dict | None        # model, tokens y latencia de la llamada (None si no hubo respuesta)


def _llamar(version: str, pregunta: str, tool: dict, provider=None) -> tuple[dict, dict]:
    prompt = load_version(version)
    user = prompt["user_template"].replace("{question}", sanitize(pregunta).strip())
    proveedor = provider or get_provider(config.CONSULTA["provider"], max_tokens=config.CONSULTA["max_tokens"])
    r = proveedor.generate(prompt["system"].strip(), [{"role": "user", "content": user.strip()}], tool)
    llamada = {"model": r.model, "prompt_tokens": r.prompt_tokens, "completion_tokens": r.completion_tokens,
               "latency_s": r.latency_s}
    return json.loads(r.text), llamada


def reescribir(pregunta: str, provider=None) -> Preparada:
    try:
        datos, llamada = _llamar("rewrite_v1", pregunta, TOOL_REESCRITA, provider)
    except (LLMError, ValueError) as error:
        logger.warning("rewrite: sin respuesta válida, se busca con la original (%s)", type(error).__name__)
        return Preparada([pregunta], True, None)
    texto = datos.get("consulta").strip() if isinstance(datos, dict) and isinstance(datos.get("consulta"), str) else ""
    return Preparada([texto], False, llamada) if texto else Preparada([pregunta], True, llamada)


def variantes(pregunta: str, provider=None) -> Preparada:
    try:
        datos, llamada = _llamar("multiquery_v1", pregunta, TOOL_VARIANTES, provider)
    except (LLMError, ValueError) as error:
        logger.warning("multi-query: sin respuesta válida, se busca solo con la original (%s)", type(error).__name__)
        return Preparada([pregunta], True, None)
    lista = datos.get("consultas") if isinstance(datos, dict) else None
    limpias = [v.strip() for v in lista if isinstance(v, str) and v.strip()] if isinstance(lista, list) else []
    unicas = list(dict.fromkeys(v for v in limpias if v != pregunta))[: config.CONSULTA["variantes"]]
    return Preparada([pregunta] + unicas, not unicas, llamada)
