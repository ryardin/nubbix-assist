# Evals de técnicas (fase 9) — corrida 20261218_003623_tecnicas

`seccion`, búsqueda vectorial. Criterio escrito antes de medir: docs/decisiones.md (2026-12-18).

## Métricas

| Set · configuración | n | recall@3 | recall@5 | MRR@5 |
|---|---|---|---|---|
| golden · base | 30 | 0.978 | 1.000 | 0.967 |
| golden · rewrite | 30 | 0.989 | 1.000 | 0.983 |
| golden · multi | 30 | 0.967 | 0.989 | 1.000 |
| golden · rerank | 30 | 1.000 | 1.000 | 1.000 |
| dificil · base | 24 | 0.938 | 0.958 | 0.958 |
| dificil · rewrite | 24 | 0.972 | 0.972 | 0.972 |
| dificil · multi | 24 | 0.875 | 0.958 | 0.875 |
| dificil · rerank | 24 | 1.000 | 1.000 | 1.000 |

## Contra `base` (bootstrap pareado; ruido = 1 pregunta o menos, o IC con el 0)

| Técnica · set · métrica | Δ (preguntas) | IC 95 % | mejoran | empeoran | ¿ruido? |
|---|---|---|---|---|---|
| rewrite · golden · recall@5 | +0.00 | [+0.000, +0.000] | — | — | sí |
| rewrite · golden · mrr@5 | +0.50 | [-0.033, +0.067] | G-20, G-28 | G-14 | sí |
| rewrite · golden · recall@3 | +0.33 | [+0.000, +0.033] | G-25 | — | sí |
| rewrite · dificil · recall@5 | +0.33 | [+0.000, +0.042] | D-16 | — | sí |
| rewrite · dificil · mrr@5 | +0.33 | [+0.000, +0.042] | D-16 | — | sí |
| rewrite · dificil · recall@3 | +0.83 | [+0.000, +0.090] | D-16, D-24 | — | sí |
| multi · golden · recall@5 | -0.33 | [-0.033, +0.000] | — | G-22 | sí |
| multi · golden · mrr@5 | +1.00 | [+0.000, +0.083] | G-20, G-28 | — | sí |
| multi · golden · recall@3 | -0.33 | [-0.033, +0.000] | — | G-22 | sí |
| multi · dificil · recall@5 | +0.00 | [+0.000, +0.000] | — | — | sí |
| multi · dificil · mrr@5 | -2.00 | [-0.167, +0.000] | — | D-20, D-22, D-23 | sí |
| multi · dificil · recall@3 | -1.50 | [-0.125, +0.000] | — | D-20, D-22, D-23 | sí |
| rerank · golden · recall@5 | +0.00 | [+0.000, +0.000] | — | — | sí |
| rerank · golden · mrr@5 | +1.00 | [+0.000, +0.083] | G-20, G-28 | — | sí |
| rerank · golden · recall@3 | +0.67 | [+0.000, +0.067] | G-25 | — | sí |
| rerank · dificil · recall@5 | +1.00 | [+0.000, +0.125] | D-16 | — | sí |
| rerank · dificil · mrr@5 | +1.00 | [+0.000, +0.125] | D-16 | — | sí |
| rerank · dificil · recall@3 | +1.50 | [+0.000, +0.167] | D-16, D-24 | — | sí |

## Por tipo (set difícil): recall@5 · MRR@5

| Tipo | base | rewrite | multi | rerank |
|---|---|---|---|---|
| coloquial (n=5) | 1.00 · 1.00 | 1.00 · 1.00 | 1.00 · 1.00 | 1.00 · 1.00 |
| compuesta (n=5) | 1.00 · 1.00 | 1.00 · 1.00 | 1.00 · 0.60 | 1.00 · 1.00 |
| ingles (n=5) | 1.00 · 1.00 | 1.00 · 1.00 | 1.00 · 1.00 | 1.00 · 1.00 |
| tipeo (n=5) | 1.00 · 1.00 | 1.00 · 1.00 | 1.00 · 1.00 | 1.00 · 1.00 |
| vaga (n=4) | 0.75 · 0.75 | 0.83 · 0.83 | 0.75 · 0.75 | 1.00 · 1.00 |

## Costo y latencia agregados (sobre la búsqueda base)

| Técnica | p50 (s) | p95 (s) | USD por consulta | USD por mes (30.000) | respaldos |
|---|---|---|---|---|---|
| rewrite | 1.74 | 4.75 | 0.0001627 | 4.88 | 0 |
| multi | 1.82 | 3.85 | 0.0002769 | 8.31 | 0 |
| rerank | 0.33 | 0.66 | 0.0001301 | 3.90 | 0 |

## Decisión según el criterio

| Técnica | calidad | latencia | costo | ¿adoptar? |
|---|---|---|---|---|
| rewrite | ❌ | ❌ | ✅ | **no** |
| multi | ❌ | ❌ | ✅ | **no** |
| rerank | ❌ | ✅ | ✅ | **no** |

**Lectura aparte:** recall@3 de `rerank` contra recall@5 de `base`: golden: +0.00 preguntas; dificil: +1.00 preguntas.
