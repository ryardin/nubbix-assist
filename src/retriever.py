"""Retrieval: de la pregunta a los chunks más relevantes de una estrategia.

Fase 2: solo búsqueda vectorial. La fase 3 agrega BM25 y la fusión RRF (modos bm25 e hybrid),
detrás de la misma función.
"""

import time
from dataclasses import dataclass

from src import config, embeddings, vector_store

MODES = ("vector",)   # La fase 3 agrega "bm25" y "hybrid"


@dataclass
class Recuperacion:
    """Resultado del retrieval, con lo que necesitan el prompt, el contrato y las métricas."""

    chunks: list[vector_store.Resultado]   # Del más al menos relevante
    strategy_id: str
    mode: str
    top_k: int
    embedding_model: str
    embedding_tokens: int                  # Tokens del embedding de la pregunta (costo)
    latency_s: float                       # Embedding de la pregunta + búsqueda


def recuperar(pregunta: str, strategy: str = config.DEFAULT_STRATEGY, mode: str = "vector",
              top_k: int = config.TOP_K, usar_cache: bool = False) -> Recuperacion:
    """Los `top_k` chunks más relevantes para la pregunta, en la estrategia indicada.

    `strategy`: "fijo" | "seccion" (config.STRATEGIES). Abre el índice verificando que se haya
    construido con el mismo modelo de embeddings (vector_store.abrir).
    `usar_cache`: solo evals y pruebas. La CLI nunca lo activa (amenaza D, src/embeddings.py).
    """
    if strategy not in config.STRATEGIES:
        raise config.ConfigError(f"Estrategia desconocida: '{strategy}'. Opciones: {', '.join(config.STRATEGIES)}.")
    if mode not in MODES:
        raise config.ConfigError(f"Modo de búsqueda no disponible: '{mode}'. Opciones: {', '.join(MODES)}.")
    if top_k < 1:
        raise config.ConfigError("top_k tiene que ser al menos 1.")

    inicio = time.perf_counter()
    strategy_id = config.STRATEGIES[strategy]
    coleccion = vector_store.abrir(strategy_id)
    embeddear = embeddings.embeddear_con_cache if usar_cache else embeddings.embeddear
    consulta = embeddear([pregunta], config.EMBEDDING["input_type_query"])
    chunks = vector_store.buscar(coleccion, consulta.vectores[0], top_k)
    return Recuperacion(
        chunks=chunks,
        strategy_id=strategy_id,
        mode=mode,
        top_k=top_k,
        embedding_model=consulta.model,
        embedding_tokens=consulta.tokens,
        latency_s=round(time.perf_counter() - inicio, 3),
    )
