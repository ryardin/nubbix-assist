"""Retrieval: de la pregunta a los chunks más relevantes de una estrategia.

Tres modos (L3 › Búsqueda híbrida):
- vector: coseno en Chroma sobre el embedding de la pregunta (paráfrasis).
- bm25:   BM25 en memoria sobre los mismos chunks (términos exactos y raros). No llama a Voyage.
- hybrid: los dos rankings de CANDIDATES_N candidatos, fusionados por posición con RRF (k = RRF_K).

En todos los modos, `Resultado.similitud` es el puntaje del modo: coseno, BM25 o RRF. Solo ordena;
los tres viven en escalas distintas y no se comparan entre modos.
"""

import time
from dataclasses import dataclass, replace

from src import config, embeddings, lexical, vector_store

MODES = config.MODES


@dataclass
class Recuperacion:
    """Resultado del retrieval, con lo que necesitan el prompt, el contrato y las métricas."""

    chunks: list[vector_store.Resultado]   # Del más al menos relevante
    strategy_id: str
    mode: str
    top_k: int
    embedding_model: str
    embedding_tokens: int                  # Tokens del embedding de la pregunta (0 en modo bm25)
    latency_s: float                       # Embedding de la pregunta + búsqueda (+ fusión)


def _vectorial(coleccion, pregunta: str, n: int, usar_cache: bool):
    embeddear = embeddings.embeddear_con_cache if usar_cache else embeddings.embeddear
    consulta = embeddear([pregunta], config.EMBEDDING["input_type_query"])
    return vector_store.buscar(coleccion, consulta.vectores[0], n), consulta


def _lexica(chunks: list[vector_store.Resultado], pregunta: str, n: int) -> list[vector_store.Resultado]:
    """BM25 armado en el momento sobre todos los chunks de la colección (18 a 30: milisegundos)."""
    por_id = {c.id: c for c in chunks}
    indice = lexical.BM25([(c.id, c.texto) for c in chunks])
    return [replace(por_id[i], similitud=round(p, 6)) for i, p in indice.buscar(pregunta, n)]


def recuperar(pregunta: str, strategy: str = config.DEFAULT_STRATEGY, mode: str = config.DEFAULT_MODE,
              top_k: int = config.TOP_K, usar_cache: bool = False) -> Recuperacion:
    """Los `top_k` chunks más relevantes para la pregunta, en la estrategia y el modo indicados.

    `strategy`: "fijo" | "seccion" (config.STRATEGIES). Abre el índice verificando que se haya
    construido con el mismo modelo de embeddings (vector_store.abrir).
    `mode`: "vector" | "bm25" | "hybrid".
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
    modelo, tokens = config.EMBEDDING["model"], 0

    if mode == "vector":
        chunks, consulta = _vectorial(coleccion, pregunta, top_k, usar_cache)
        modelo, tokens = consulta.model, consulta.tokens
    elif mode == "bm25":
        chunks = _lexica(vector_store.todos(coleccion), pregunta, top_k)
    else:
        n = max(config.CANDIDATES_N, top_k)
        vectoriales, consulta = _vectorial(coleccion, pregunta, n, usar_cache)
        modelo, tokens = consulta.model, consulta.tokens
        lexicos = _lexica(vector_store.todos(coleccion), pregunta, n)
        por_id = {c.id: c for c in vectoriales + lexicos}
        fusion = lexical.fusion_rrf([[c.id for c in vectoriales], [c.id for c in lexicos]], k=config.RRF_K)
        chunks = [replace(por_id[i], similitud=round(p, 6)) for i, p in fusion[:top_k]]

    return Recuperacion(
        chunks=chunks,
        strategy_id=strategy_id,
        mode=mode,
        top_k=top_k,
        embedding_model=modelo,
        embedding_tokens=tokens,
        latency_s=round(time.perf_counter() - inicio, 3),
    )
