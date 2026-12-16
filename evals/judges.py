"""Jueces LLM de los evals de generación (L5 › Groundedness y faithfulness; Relevancia y correctitud).

    from evals.judges import juzgar_faithfulness, juzgar_correctness
    v = juzgar_faithfulness([(chunk_id, texto), ...], pregunta, respuesta)
    v = juzgar_correctness(pregunta, referencia, respuesta)

Cada función hace UNA llamada al proveedor del juez (config.JUDGE_PROVIDER, distinto del
generador) con tool calling forzado: el schema sale de un modelo Pydantic, igual que el
generador. Devuelve un dict con el veredicto, su puntaje y la llamada (tokens, latencia), para
guardarlo en la caché de la corrida (rows.jsonl) y recalcular sin volver a llamar (L5).

Si la salida no valida, el veredicto es None y `error` dice por qué: un veredicto ilegible no
se convierte en un puntaje (L5: "inventaría un resultado"). Tampoco se reintenta: un juez que
necesita correcciones para responder es un dato de su calibración, no algo que esconder.
"""

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from src import config
from src.generator import _CITA
from src.prompts import PROMPTS_DIR, format_chunks, load_yaml, sanitize
from src.providers import get_provider
from src.providers.base import LLMError

PUNTAJE_CORRECTITUD = {"correcta": 1.0, "parcial": 0.5, "incorrecta": 0.0}


class Afirmacion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # El orden importa: primero copia la respuesta, después busca la evidencia y recién ahí decide.
    # Los dos campos nuevos tienen default para poder leer los veredictos guardados de la v1.0 y la v1.1.
    fragmento_respuesta: str = Field(default="", max_length=600)
    texto: str = Field(min_length=1, max_length=400)
    evidencia: str = Field(default="", max_length=800)
    respaldada: bool


class VeredictoFaithfulness(BaseModel):
    model_config = ConfigDict(extra="forbid")
    afirmaciones: list[Afirmacion] = Field(max_length=30)


class VeredictoCorrectitud(BaseModel):
    model_config = ConfigDict(extra="forbid")
    veredicto: Literal["correcta", "parcial", "incorrecta"]
    motivo: str = Field(min_length=1, max_length=400)


TOOLS = {
    "judge_faithfulness": {
        "name": "registrar_afirmaciones",
        "description": "Registra las afirmaciones atómicas de la respuesta y si el contexto respalda cada una.",
        "schema": VeredictoFaithfulness.model_json_schema(),
        "model": VeredictoFaithfulness,
    },
    "judge_correctness": {
        "name": "registrar_correctitud",
        "description": "Registra si la respuesta coincide con la referencia en lo esencial.",
        "schema": VeredictoCorrectitud.model_json_schema(),
        "model": VeredictoCorrectitud,
    },
}


def sin_citas(texto: str) -> str:
    """La respuesta sin las marcas [chunk_id]: el juez decide por el contenido, no por la cita."""
    return " ".join(re.sub(r"\s*" + _CITA.pattern, "", texto).split())


def _llamar(nombre: str, reemplazos: dict[str, str]) -> dict:
    prompt = load_yaml(PROMPTS_DIR / f"{nombre}.yaml")
    user = prompt["user_template"]
    for marcador, valor in reemplazos.items():
        user = user.replace("{" + marcador + "}", valor)
    tool = TOOLS[nombre]
    provider = get_provider(config.JUDGE_PROVIDER)
    salida = {"prompt": f"{nombre}@{prompt['version']}", "veredicto": None, "error": None, "call": None}
    try:
        response = provider.generate(prompt["system"].strip(), [{"role": "user", "content": user.strip()}], tool)
    except LLMError as error:
        salida["error"] = f"sin_respuesta: {type(error).__name__}"
        return salida
    salida["call"] = {"provider": provider.name, "model": response.model, "prompt_tokens": response.prompt_tokens,
                      "completion_tokens": response.completion_tokens, "cached_tokens": response.cached_tokens,
                      "latency_s": response.latency_s, "api_attempts": response.attempts}
    try:
        salida["veredicto"] = tool["model"].model_validate_json(response.text).model_dump()
    except ValidationError as error:
        salida["error"] = "ilegible: " + ", ".join(e["type"] for e in error.errors(include_input=False))
    return salida


def juzgar_faithfulness(chunks_citados: list[tuple[str, str]], pregunta: str, respuesta: str) -> dict:
    """Afirmaciones atómicas → respaldadas o no, contra los chunks CITADOS (decisión de la fase 6).

    La pregunta solo sirve para interpretar la respuesta (qué afirma un "Sí"), no como fuente:
    cambio de la calibración, docs/decisiones.md.
    """
    return _llamar("judge_faithfulness", {"context": format_chunks(chunks_citados), "question": sanitize(pregunta),
                                          "answer": sanitize(sin_citas(respuesta))})


def juzgar_correctness(pregunta: str, referencia: str, respuesta: str) -> dict:
    """correcta / parcial / incorrecta contra la respuesta de referencia del golden."""
    return _llamar("judge_correctness", {"question": sanitize(pregunta), "reference": sanitize(referencia),
                                         "answer": sanitize(sin_citas(respuesta))})


def faithfulness(juicio: dict | None) -> float | None:
    """Fracción de afirmaciones respaldadas (L5). None si no hubo juicio, si fue ilegible o si no hay afirmaciones."""
    if not juicio or not juicio.get("veredicto"):
        return None
    afirmaciones = juicio["veredicto"]["afirmaciones"]
    if not afirmaciones:
        return None
    return sum(a["respaldada"] for a in afirmaciones) / len(afirmaciones)


def correctitud(juicio: dict | None) -> float | None:
    if not juicio or not juicio.get("veredicto"):
        return None
    return PUNTAJE_CORRECTITUD[juicio["veredicto"]["veredicto"]]
