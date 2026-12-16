# Evals de generación — corrida 20261214_192114_generation

vector · k=5 · generador fijo `gemini` · jueces `anthropic` (L5). Faithfulness contra los chunks CITADOS; correctitud contra la referencia del golden.

## Global

| Métrica | fijo | seccion |
|---|---|---|
| Filas (errores) | 36 (0) | 36 (0) |
| Faithfulness (n con veredicto) | 0.925 (30) | 0.956 (30) |
| Correctitud (1 / 0,5 / 0) | 0.950 (28 / 1 / 1) | 0.950 (28 / 1 / 1) |
| Hechos clave presentes | 92.9% | 97.6% |
| Citas pertinentes | 0.967 | 0.992 |
| Abstención correcta (fuera de base) | 6/6 | 5/6 |
| Abstención indebida (con respuesta) | 0/30 | 0/30 |
| Reintentos de validación (citas · schema) | 0 (0 · 0) | 0 (0 · 0) |
| Veredictos ilegibles | 0 | 0 |
| Latencia retrieval p50 / p95 (s) | 0.00 / 0.00 | 0.00 / 0.00 |
| Latencia generation p50 / p95 (s) | 2.40 / 6.26 | 1.71 / 4.54 |
| Latencia total p50 / p95 (s) | 2.40 / 6.27 | 1.72 / 4.54 |
| USD por consulta (generación) | 0.000624 | 0.000624 |
| USD de la corrida (generación · jueces) | 0.0224 · 0.0178 | 0.0225 · 0.0185 |
| Modelos | gemini:gemini-3.5-flash-lite | gemini:gemini-3.5-flash-lite |

## Correctitud · faithfulness por tipo

| Estrategia | cruza_documentos (n=5) | hard_negative (n=5) | parafrasis (n=7) | simple (n=8) | termino_exacto (n=5) |
|---|---|---|---|---|---|
| fijo | 0.90 · 1.00 | 0.80 · 0.75 | 1.00 · 0.86 | 1.00 · 1.00 | 1.00 · 1.00 |
| seccion | 1.00 · 0.95 | 0.90 · 0.83 | 0.86 · 0.96 | 1.00 · 1.00 | 1.00 · 1.00 |

## Diagnóstico (L5 › ¿falló el retrieval o la generación?)

| Estrategia | funciona | retrieval | generación (agrega datos) | generación o etiqueta | sin veredicto |
|---|---|---|---|---|---|
| fijo | 24 | G-22 | G-12, G-14, G-28, G-29, G-30 | — | — |
| seccion | 26 | — | G-10, G-25, G-28, G-29 | — | — |

## Dónde falla cada una

| Estrategia | faithfulness < 1 | parciales | incorrectas | faltan hechos clave | no se abstuvo (fuera de base) | abstención indebida | veredicto ilegible | error |
|---|---|---|---|---|---|---|---|---|
| fijo | G-12, G-14, G-28, G-29, G-30 | G-22 | G-29 | G-21, G-22 | — | — | — | — |
| seccion | G-10, G-25, G-28, G-29 | G-29 | G-10 | G-25 | G-34 | — | — | — |

## fijo − seccion: ¿es ruido? (bootstrap pareado, criterio de la fase 5)

| Métrica | n | Δ (preguntas) | IC 95 % | mejoran / empeoran | ¿ruido? |
|---|---|---|---|---|---|
| correctitud | 30 | +0.0 | [-0.067, +0.083] | 1 / 2 | sí |
| faithfulness | 30 | -0.9 | [-0.092, +0.025] | 3 / 3 | sí |

## Hipótesis (escritas antes de correr)

- H1 (faithfulness ≥ 0,90 en seccion): 0.956 → se cumple
- H2 (abstención correcta 6/6 e indebida ≤ 1/30): 5/6 y 0/30 → NO se cumple
- H4 (hechos clave ≥ 90 % en seccion): 97.6% → se cumple
- H3 (fijo responde peor G-22 y la falla es de retrieval): fijo: recall 0.67, corr 0.5, faith 1.0, retrieval; seccion: recall 1.00, corr 1.0, faith 1.0, funciona
- H5 (G-28 es falla de generación): fijo: recall 1.00, corr 1.0, faith 0.5, generacion_agrega; seccion: recall 1.00, corr 1.0, faith 0.5, generacion_agrega
