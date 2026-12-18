# rerank · k=3 contra base · k=5 en generación (fase 9) — corrida 20261218_092019_rerank_k3

Generador gemini fijo, jueces de la fase 6. Criterio escrito antes de generar: docs/decisiones.md (2026-12-18).

| Set · config | n | recall | correctitud | faithfulness | hechos clave | citas pertinentes | abst. indebida | errores |
|---|---|---|---|---|---|---|---|---|
| golden · base | 30 | 1.000 | 0.950 | 0.947 | 97.6% | 1.000 | 0 | 0 |
| golden · rerank3 | 30 | 1.000 | 0.950 | 0.981 | 97.6% | 1.000 | 0 | 0 |
| dificil · base | 24 | 0.958 | 0.958 | 0.964 | 91.7% | 1.000 | 1 | 0 |
| dificil · rerank3 | 24 | 1.000 | 0.979 | 0.972 | 97.2% | 0.979 | 0 | 0 |

**Abstención correcta (fuera de base):** base 6/6; rerank3 6/6

## rerank3 − base (bootstrap pareado; ruido = 1 pregunta o menos, o IC con el 0)

| Set · métrica | n | Δ (preguntas) | IC 95 % | mejoran | empeoran | ¿ruido? |
|---|---|---|---|---|---|---|
| golden · correctitud | 30 | +0.00 | [+0.000, +0.000] | — | — | sí |
| golden · faithfulness | 30 | +1.00 | [+0.000, +0.078] | G-28, G-29, G-30 | — | sí |
| dificil · correctitud | 24 | +0.50 | [+0.000, +0.062] | D-16 | — | sí |
| dificil · faithfulness | 23 | +0.17 | [-0.022, +0.043] | D-12 | D-14 | sí |

## Costo y latencia por consulta

| Config | tokens de prompt | USD generación | USD rerank | USD total | total p50 / p95 (s) | generación p95 (s) | reintentos (citas) | modelos |
|---|---|---|---|---|---|---|---|---|
| base | 1369 | 0.000619 | 0.000000 | 0.000619 | 2.71 / 7.86 | 7.85 | 0 (0) | gemini:gemini-3.5-flash-lite |
| rerank3 | 1097 | 0.000546 | 0.000130 | 0.000676 | 3.25 / 8.09 | 7.37 | 0 (0) | gemini:gemini-3.5-flash-lite |

## Decisión según el criterio

- No empeora (calidad y abstención): ✅
- Ganancia visible (correctitud, mejoran > empeoran): ✅ (1 contra 0)
- Latencia (re-ranking p95 ≤ 1.0 s): ✅ (+0.66 s)
- Costo (Δ neto ≤ USD 10 por mes): ✅ (USD +1.72 por mes)
- **¿Adoptar `rerank · k=3`? sí**
