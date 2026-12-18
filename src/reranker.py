"""Re-ranking con Voyage rerank-2.5 (L4 › Re-ranking con cross-encoders).

Es un "servicio de re-ranking gestionado" (L4 › Alternativas al cross-encoder local): lee la
pregunta y cada fragmento juntos, como un cross-encoder, pero corre en Voyage. Se eligió en la
fase 9 porque no suma dependencias (el SDK ya está instalado) y ve los mismos chunks que Voyage
ya recibe para los embeddings (docs/decisiones.md, 2026-12-18).

Reglas de L4 que respeta:
- se reordenan TODOS los candidatos y recién después se corta al top-k;
- los puntajes no son probabilidades: solo ordenan los candidatos de una consulta.

Lo usa el modo `rerank` de src/retriever.py (candidatos de la búsqueda híbrida), el de producción
desde la fase 9: pasó el criterio con k=3 en generación (docs/decisiones.md, 2026-12-18). También
lo usan los evals de la fase 9.
"""

import time
from dataclasses import dataclass, replace

from src import config, embeddings, vector_store


@dataclass
class Reordenamiento:
    chunks: list[vector_store.Resultado]   # Del más al menos relevante; similitud = puntaje del re-ranker
    tokens: int                            # Lo que factura Voyage (la pregunta cuenta una vez por fragmento)
    latency_s: float
    model: str


def reordenar(pregunta: str, candidatos: list[vector_store.Resultado], top_k: int | None = None) -> Reordenamiento:
    """Los candidatos reordenados por el re-ranker; con `top_k`, solo los primeros."""
    inicio = time.perf_counter()
    modelo = config.RERANK["model"]
    r = embeddings._get_cliente().rerank(pregunta, [c.texto for c in candidatos], model=modelo, top_k=top_k)
    chunks = [replace(candidatos[x.index], similitud=round(x.relevance_score, 6)) for x in r.results]
    return Reordenamiento(chunks=chunks, tokens=r.total_tokens, latency_s=round(time.perf_counter() - inicio, 3), model=modelo)
