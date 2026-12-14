# Evals de retrieval — corrida 20261214_182435_retrieval

> **PROVISORIO:** 30 de 30 preguntas sin revisión humana.

30 preguntas con respuesta. Cobertura por evidencia textual (L5).

## Global

| Estrategia | Modo | k | Recall | Precision | Hit | MRR | Tokens de contexto | Latencia p50 / p95 (s) |
|---|---|---|---|---|---|---|---|---|
| fijo | bm25 | 3 | 0.700 | 0.311 | 0.733 | 0.644 | 261 | 0.005 / 0.005 |
| fijo | bm25 | 5 | 0.878 | 0.233 | 0.900 | 0.683 | 417 | 0.005 / 0.005 |
| fijo | hybrid | 3 | 0.978 | 0.422 | 1.000 | 0.844 | 293 | 0.007 / 0.008 |
| fijo | hybrid | 5 | 0.978 | 0.253 | 1.000 | 0.844 | 490 | 0.007 / 0.008 |
| fijo | vector | 3 | 0.967 | 0.411 | 1.000 | 0.894 | 293 | 0.002 / 0.003 |
| fijo | vector | 5 | 0.989 | 0.260 | 1.000 | 0.894 | 487 | 0.002 / 0.003 |
| seccion | bm25 | 3 | 0.856 | 0.367 | 0.867 | 0.811 | 341 | 0.004 / 0.004 |
| seccion | bm25 | 5 | 0.889 | 0.227 | 0.900 | 0.818 | 518 | 0.004 / 0.004 |
| seccion | hybrid | 3 | 1.000 | 0.422 | 1.000 | 0.978 | 405 | 0.006 / 0.006 |
| seccion | hybrid | 5 | 1.000 | 0.253 | 1.000 | 0.978 | 668 | 0.006 / 0.006 |
| seccion | vector | 3 | 0.978 | 0.400 | 1.000 | 0.967 | 399 | 0.002 / 0.003 |
| seccion | vector | 5 | 1.000 | 0.253 | 1.000 | 0.967 | 663 | 0.002 / 0.003 |

## Recall@5 y MRR@5 por tipo de pregunta

| Estrategia · modo | cruza_documentos (n=5) | hard_negative (n=5) | parafrasis (n=7) | simple (n=8) | termino_exacto (n=5) |
|---|---|---|---|---|---|
| fijo · bm25 | 0.87 · 0.90 | 1.00 · 0.75 | 0.57 · 0.29 | 1.00 · 0.84 | 1.00 · 0.69 |
| fijo · hybrid | 0.87 · 0.80 | 1.00 · 0.80 | 1.00 · 0.90 | 1.00 · 0.88 | 1.00 · 0.80 |
| fijo · vector | 0.93 · 0.90 | 1.00 · 0.90 | 1.00 · 0.93 | 1.00 · 0.94 | 1.00 · 0.77 |
| seccion · bm25 | 0.93 · 1.00 | 1.00 · 0.84 | 0.57 · 0.43 | 1.00 · 0.92 | 1.00 · 1.00 |
| seccion · hybrid | 1.00 · 1.00 | 1.00 · 0.87 | 1.00 · 1.00 | 1.00 · 1.00 | 1.00 · 1.00 |
| seccion · vector | 1.00 · 1.00 | 1.00 · 0.90 | 1.00 · 1.00 | 1.00 · 1.00 | 1.00 · 0.90 |

## ¿Es ruido? Contra la línea base `seccion · vector · 5`

Bootstrap pareado por pregunta (10.000 sorteos) y McNemar sobre hit. Diferencia en preguntas: con 30, 1 = 3,3 pts.

| Configuración | Δ recall (preguntas) | IC 95 % Δ recall | Δ MRR | IC 95 % Δ MRR | hit: gana / pierde · p |
|---|---|---|---|---|---|
| fijo · bm25 · 3 | -9.0 | [-0.456, -0.144] | -0.322 | [-0.483, -0.167] | 0 / 8 · 0.008 |
| fijo · bm25 · 5 | -3.7 | [-0.244, -0.022] | -0.284 | [-0.427, -0.142] | 0 / 3 · 0.250 |
| fijo · hybrid · 3 | -0.7 | [-0.067, +0.000] | -0.122 | [-0.217, -0.033] | 0 / 0 · 1.000 |
| fijo · hybrid · 5 | -0.7 | [-0.067, +0.000] | -0.122 | [-0.217, -0.033] | 0 / 0 · 1.000 |
| fijo · vector · 3 | -1.0 | [-0.089, +0.000] | -0.072 | [-0.156, +0.006] | 0 / 0 · 1.000 |
| fijo · vector · 5 | -0.3 | [-0.033, +0.000] | -0.072 | [-0.156, +0.006] | 0 / 0 · 1.000 |
| seccion · bm25 · 3 | -4.3 | [-0.278, -0.033] | -0.156 | [-0.289, -0.033] | 0 / 4 · 0.125 |
| seccion · bm25 · 5 | -3.3 | [-0.233, -0.011] | -0.149 | [-0.282, -0.033] | 0 / 3 · 0.250 |
| seccion · hybrid · 3 | +0.0 | [+0.000, +0.000] | +0.011 | [-0.017, +0.050] | 0 / 0 · 1.000 |
| seccion · hybrid · 5 | +0.0 | [+0.000, +0.000] | +0.011 | [-0.017, +0.050] | 0 / 0 · 1.000 |
| seccion · vector · 3 | -0.7 | [-0.067, +0.000] | +0.000 | [+0.000, +0.000] | 0 / 0 · 1.000 |

## Preguntas que fallan (L5: el promedio esconde dónde falla)

| Estrategia · modo | recall@3 < 1 | recall@5 < 1 | chunk útil no primero (k=5) |
|---|---|---|---|
| fijo · bm25 | G-03, G-09, G-12, G-14, G-15, G-18, G-19, G-22, G-25, G-28 | G-09, G-14, G-15, G-22 | G-03, G-07, G-10, G-11, G-12, G-18, G-19, G-21, G-27, G-28 |
| fijo · hybrid | G-22 | G-22 | G-03, G-07, G-12, G-18, G-19, G-21, G-22, G-27, G-28 |
| fijo · vector | G-22, G-25 | G-22 | G-05, G-12, G-18, G-19, G-21, G-28 |
| seccion · bm25 | G-09, G-14, G-15, G-22, G-28 | G-09, G-14, G-15, G-22 | G-03, G-10, G-11, G-28 |
| seccion · hybrid | — | — | G-28 |
| seccion · vector | G-25 | — | G-20, G-28 |

## Decisión según el criterio escrito antes de correr

**seccion · vector · k=5** (provisoria)

- Estrategia: recall@5 empatado (fijo·vector contra seccion·hybrid: 0.3 preguntas de diferencia); gana seccion por MRR (+0.083; IC95 de fijo − seccion: [-0.161, -0.017]).
- Modo: vector (hybrid no mejora más allá del ruido).
- k: 5 (recall@3 0.978 · recall@5 1.000).
