"""Métricas: una línea JSON por consulta en data/metrics.jsonl (append-only).

Cada línea responde preguntas de costo, latencia y consumo, y NUNCA lleva texto (ni la
pregunta, ni los chunks, ni la respuesta): amenaza D, logs leídos por otros empleados.
La pregunta se registra solo como question_hash (HMAC con sal, ver safe_log.py).

Reutilizado del PI_1 (docs/reutilizacion.md, §2.4): load_pricing(), call_cost(),
guard_block() y append() sin cambios de lógica.
build_record() se escribe en la fase 2, cuando exista el resultado del pipeline: en PI_2 la
línea lleva latencia POR ETAPA (retrieval / generación, L4 "Desglosar la latencia"), tokens del
embedding de la pregunta, strategy, mode, top_k y cantidad de chunks citados.
"""

import json
import logging
import os
from pathlib import Path

import yaml

from src.config import PROJECT_ROOT

logger = logging.getLogger(__name__)

# NUBBIX_METRICS_FILE (opcional) redirige el archivo: lo usan las pruebas, para no mezclar
# consultas de prueba con las métricas reales.
METRICS_FILE = Path(os.getenv("NUBBIX_METRICS_FILE") or PROJECT_ROOT / "data" / "metrics.jsonl")
PRICING_FILE = PROJECT_ROOT / "config" / "pricing.yaml"

_pricing_cache: dict | None = None


def load_pricing() -> dict:
    """Lee config/pricing.yaml una sola vez por proceso."""
    global _pricing_cache
    if _pricing_cache is None:
        with open(PRICING_FILE, encoding="utf-8") as file:
            _pricing_cache = yaml.safe_load(file)
    return _pricing_cache


def call_cost(call: dict, pricing: dict) -> float | None:
    """Costo en USD de una llamada, con el precio de lista de su modelo.

    Sirve igual para un LLM y para los embeddings: en un embedding, completion_tokens es 0.
    Devuelve None si el modelo no está en pricing.yaml: un costo desconocido no se
    inventa como 0 (eso escondería el problema). Se avisa por el log.
    """
    prices = pricing["models"].get(call["model"])
    if prices is None:
        logger.warning("Modelo sin precio en config/pricing.yaml: %s", call["model"])
        return None
    cost = (call["prompt_tokens"] * prices["input"] + call["completion_tokens"] * prices["output"]) / 1_000_000
    return round(cost, 8)


def guard_block(d_input, d_output, pricing: dict) -> tuple[dict | None, float | None]:
    """Bloque `guard` de la métrica (acciones y códigos, NUNCA texto) y el costo de la moderación.

    Sin guardrails (evals de calidad, --sin-guardrails) devuelve (None, 0.0).
    """
    decisions = [d for d in (d_input, d_output) if d is not None]
    if not decisions:
        return None, 0.0
    usage = [item for d in decisions for item in d.usage]
    costs = [call_cost(item, pricing) for item in usage]
    cost = None if None in costs else round(sum(costs), 8)

    def summary(d):
        return None if d is None else {"action": d.action, "codes": d.codes}

    block = {
        "policy_version": decisions[0].policy_version,
        "input": summary(d_input),
        "output": summary(d_output),
        "tokens": sum(item["prompt_tokens"] + item["completion_tokens"] for item in usage),
        "latency_s": round(sum(d.latency_s for d in decisions), 3),
        # Puntajes por clasificador: números, sin texto. Sirven para calibrar los umbrales.
        "scores": {"input": d_input.scores if d_input else None, "output": d_output.scores if d_output else None},
    }
    return block, cost


def append(record: dict, path: Path = METRICS_FILE) -> None:
    """Agrega una línea al final del archivo (append-only: nunca se reescribe).

    Si no se puede escribir (disco lleno, permisos), se avisa y se sigue: perder una
    métrica no debe tirar abajo una consulta que salió bien.
    """
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8", newline="\n") as file:
            file.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError as error:
        logger.warning("No se pudo escribir la métrica en %s: %s", path, error)
