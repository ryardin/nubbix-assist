"""Métricas: una línea JSON por consulta en data/metrics.jsonl (append-only).

Cada línea responde preguntas de costo, latencia y consumo, y NUNCA lleva texto (ni la
pregunta, ni los chunks, ni la respuesta): amenaza D, logs leídos por otros empleados.
La pregunta se registra solo como question_hash (HMAC con sal, ver safe_log.py).

Reutilizado del PI_1 (docs/reutilizacion.md, §2.4): load_pricing(), call_cost(),
guard_block() y append() sin cambios de lógica. build_record() se adaptó al RAG (fase 2): la
línea lleva latencia POR ETAPA (retrieval / generación, L4 "Desglosar la latencia"), tokens y
costo del embedding de la pregunta (y del re-ranking, fase 9), strategy, mode, top_k y cuántos
chunks se citaron.
"""

import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path

import yaml

from src.config import PROJECT_ROOT
from src.safe_log import question_hash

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


def build_record(
    *,
    request_id: str,
    question: str,
    status: str,
    latency_s: float,
    strategy: str,
    mode: str,
    top_k: int | None,
    prompt_version: str,
    result=None,
    calls: list[dict] | None = None,
    retrieval=None,
    guard_input=None,
    source: str = "cli",
) -> dict:
    """Arma la línea de métricas de una consulta, haya salido bien o no.

    - `status`: "ok" o el tipo de error ("consulta_invalida", "contrato_invalido", ...).
    - `result`: el RAGResult si salió bien. Si falló, se pasan `calls` y `retrieval` del error:
      lo que se llegó a gastar también cuesta.
    - `source`: "cli", "ui" (app.py) o "eval", para separar el uso real de las corridas de evaluación.

    Amenaza D: NUNCA texto (ni pregunta, ni chunks, ni respuesta) y tampoco los ids de los chunks
    (revelan el tema: "Licencias por Enfermedad"). Solo cantidades, tiempos, costos y el hash.
    """
    pricing = load_pricing()
    if result is not None:
        calls, retrieval = result.calls, result.retrieval
    calls = calls or []

    call_records = [{**call, "cost_usd": call_cost(call, pricing)} for call in calls]
    costs = [call["cost_usd"] for call in call_records]
    # Si alguna llamada no tiene precio, el total tampoco se conoce (no se suma de menos).
    generation_cost = None if None in costs else round(sum(costs), 8)

    embedding = rerank = None
    embedding_cost = rerank_cost = 0.0
    if retrieval is not None:
        embedding_cost = call_cost({"model": retrieval.embedding_model, "prompt_tokens": retrieval.embedding_tokens,
                                    "completion_tokens": 0}, pricing)
        embedding = {"model": retrieval.embedding_model, "tokens": retrieval.embedding_tokens}
        if retrieval.rerank_model or retrieval.rerank_respaldo:
            rerank = {"model": retrieval.rerank_model, "tokens": retrieval.rerank_tokens,
                      "respaldo": retrieval.rerank_respaldo}
            if retrieval.rerank_model:
                rerank_cost = call_cost({"model": retrieval.rerank_model, "prompt_tokens": retrieval.rerank_tokens,
                                         "completion_tokens": 0}, pricing)

    if result is not None:
        guard, guard_cost = guard_block(result.guard_input, result.guard_output, pricing)
    else:
        guard, guard_cost = guard_block(guard_input, None, pricing)

    parts = (generation_cost, embedding_cost, rerank_cost, guard_cost)
    total_cost = None if None in parts else round(sum(parts), 8)

    return {
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "request_id": request_id,
        "source": source,
        "status": status,
        "prompt_version": prompt_version,
        "strategy": strategy,
        "mode": mode,
        # El k que se usó de verdad: el respaldo sin re-ranker usa otro.
        "top_k": retrieval.top_k if retrieval is not None else top_k,
        "provider": result.provider if result is not None else None,
        "model": result.model if result is not None else None,
        "validation_retries": result.validation_retries if result is not None else None,
        "providers_tried": list(dict.fromkeys(call["provider"] for call in calls)),
        "auth_errors": sorted({call["provider"] for call in calls if call["outcome"] == "auth_error"}),
        # Tokens de GENERACIÓN (todas sus llamadas). Los del embedding van en `embedding`.
        "tokens": {
            "prompt": sum(call["prompt_tokens"] for call in calls),
            "completion": sum(call["completion_tokens"] for call in calls),
            "total": sum(call["prompt_tokens"] + call["completion_tokens"] for call in calls),
            "cached": sum(call.get("cached_tokens", 0) for call in calls),
        },
        "embedding": embedding,
        "rerank": rerank,
        "cost_usd": {"generation": generation_cost, "embedding": embedding_cost, "rerank": rerank_cost,
                     "guard": guard_cost, "total": total_cost},
        # Latencia por etapa (L4, "Desglosar la latencia"): sin esto no se sabe qué optimizar.
        "latency_s": {
            "total": round(latency_s, 3),
            "retrieval": retrieval.latency_s if retrieval is not None else None,
            "generation": result.generation_latency_s if result is not None else None,
        },
        # Cantidades, no ids (amenaza D).
        "chunks": {
            "retrieved": len(retrieval.chunks) if retrieval is not None else 0,
            "cited": len(result.output.chunks_related) if result is not None else 0,
        },
        "abstained": result.abstained if result is not None else None,
        "calls": call_records,
        "guard": guard,
        "question_hash": question_hash(question),
        "question_chars": len(question),
        "pricing_version": pricing["version"],
    }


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
