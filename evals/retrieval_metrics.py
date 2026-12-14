"""Métricas de retrieval por pregunta (L5 › Precision/recall de retrieval).

    precision@k = chunks del top-k que cubren alguna pieza / k
    recall@k    = piezas de evidencia cubiertas en el top-k / piezas
    hit@k       = apareció al menos un chunk que cubre una pieza
    rr@k        = 1 / posición del primer chunk que cubre una pieza (0 si no aparece)

La cobertura sale de las etiquetas que deriva evals/label_chunks.py desde la evidencia textual
(un chunk cubre una pieza si la contiene entera): la misma definición para las dos estrategias.
Pieza partida (no entra entera en ningún chunk): cuenta como cubierta solo si se recuperaron
TODOS los chunks que la contienen en parte. Es la opción conservadora.
"""


def pieza_cubierta(ids_top: set[str], chunks_pieza: list[str], partida: bool) -> bool:
    if partida:
        return bool(chunks_pieza) and all(c in ids_top for c in chunks_pieza)
    return any(c in ids_top for c in chunks_pieza)


def metricas(ids_recuperados: list[str], chunks_por_pieza: list[list[str]], partidas: list[int], k: int) -> dict:
    """Métricas de una pregunta con respuesta, sobre los primeros k ids recuperados (en orden)."""
    top = ids_recuperados[:k]
    ids_top = set(top)
    utiles = {c for ids in chunks_por_pieza for c in ids}
    cubre = [c in utiles for c in top]
    cubiertas = sum(pieza_cubierta(ids_top, ids, i in partidas) for i, ids in enumerate(chunks_por_pieza))
    primera = next((i for i, c in enumerate(cubre, 1) if c), None)
    return {
        "precision": sum(cubre) / k,
        "recall": cubiertas / len(chunks_por_pieza),
        "hit": primera is not None,
        "rr": 1 / primera if primera else 0.0,
        "piezas": len(chunks_por_pieza),
        "piezas_cubiertas": cubiertas,
    }
