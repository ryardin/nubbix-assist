"""¿La diferencia entre dos configuraciones es real o puede ser azar del dataset? (adaptado del PI_1)

Se sortean PREGUNTAS con reposición, y en cada sorteo las dos configuraciones se miden sobre las
mismas preguntas (comparación pareada): si una pregunta es difícil, lo es para las dos.
Si el intervalo del 95 % de la diferencia incluye el 0, no se distingue del azar.

Con efecto techo (las dos aciertan casi todo), el bootstrap es optimista: si una nunca pierde,
ningún sorteo inventa un caso en contra. Por eso también se informa McNemar exacto sobre las
preguntas discordantes en una métrica binaria (una acierta y la otra no).
"""

import random
from math import comb

ITERATIONS = 10_000
SEED = 20261214        # fija: el mismo resultado en cada ejecución


def _percentil(valores: list[float], q: float) -> float:
    ordenados = sorted(valores)
    return ordenados[min(len(ordenados) - 1, int(q * len(ordenados)))]


def diferencia_pareada(a: dict[str, float], b: dict[str, float], iteraciones: int = ITERATIONS,
                       seed: int = SEED) -> dict:
    """Diferencia de medias (a − b) por pregunta, con IC 95 % por bootstrap.

    `a` y `b`: {id_pregunta: valor}, con las mismas preguntas.
    `diferencia_preguntas`: la suma de las diferencias, en "preguntas" (L5 › Tamaño: con 30, 1 = 3,3 pts).
    """
    ids = sorted(a)
    if set(ids) != set(b):
        raise ValueError("Las dos configuraciones tienen que medirse sobre las mismas preguntas.")
    deltas = {i: a[i] - b[i] for i in ids}
    rng = random.Random(seed)
    medias = []
    for _ in range(iteraciones):
        muestra = rng.choices(ids, k=len(ids))
        medias.append(sum(deltas[i] for i in muestra) / len(ids))
    return {
        "diferencia": sum(deltas.values()) / len(ids),
        "diferencia_preguntas": sum(deltas.values()),
        "ic95": (_percentil(medias, 0.025), _percentil(medias, 0.975)),
        "mejoran": sum(d > 0 for d in deltas.values()),
        "empeoran": sum(d < 0 for d in deltas.values()),
    }


def mcnemar(a: dict[str, bool], b: dict[str, bool]) -> tuple[int, int, float]:
    """(gana a, gana b, p exacto a dos colas) sobre las preguntas discordantes."""
    gana_a = sum(a[i] and not b[i] for i in a)
    gana_b = sum(b[i] and not a[i] for i in a)
    n = gana_a + gana_b
    if n == 0:
        return gana_a, gana_b, 1.0
    cola = sum(comb(n, k) for k in range(min(gana_a, gana_b) + 1)) / 2**n
    return gana_a, gana_b, min(1.0, 2 * cola)


def es_ruido(comparacion: dict, umbral_preguntas: float = 1.0) -> bool:
    """Criterio de la fase 5: empate si la diferencia es de 1 pregunta o menos, o si el IC incluye el 0."""
    bajo, alto = comparacion["ic95"]
    return abs(comparacion["diferencia_preguntas"]) <= umbral_preguntas or bajo <= 0 <= alto
