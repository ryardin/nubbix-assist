"""Evals de la fase 9: re-ranking, query rewriting y multi-query (L4) contra la búsqueda vectorial.

Uso:
    python -m evals.run_tecnicas                       # corre todo y escribe evals/results/<fecha>_tecnicas/
    python -m evals.run_tecnicas --limit 3             # prueba rápida: 3 preguntas por set
    python -m evals.run_tecnicas --resume <carpeta>    # retoma lo que cortó una cuota
    python -m evals.run_tecnicas --summary <carpeta>   # recalcula el resumen

Dos sets, solo `seccion` (decidida en la fase 5):
- golden: las 30 preguntas con respuesta. Una técnica no tiene que empeorarlo.
- difícil: evals/dificiles.jsonl, 24 preguntas del golden mal escritas a propósito. Ahí puede ganar.

Configuraciones (todas recuperan con embeddings vectoriales; la línea base es la de producción):
- base:    la pregunta original, top-k.
- rewrite: la consulta reescrita por src/consulta.py, top-k.
- multi:   la original + hasta 3 variantes, CANDIDATES_N por cada una, fusionadas con RRF.
- rerank:  los CANDIDATES_N candidatos de base, reordenados por src/reranker.py.

Criterio e hipótesis, escritos antes de medir: docs/decisiones.md (2026-12-18, fase 9).
Las preguntas son de evals, no de empleados: usan la caché de embeddings (amenaza D).
"""

import argparse
import json
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

import voyageai

from src import config, consulta, embeddings, lexical, metrics, reranker, vector_store
from evals import runner
from evals.bootstrap import diferencia_pareada, es_ruido
from evals.retrieval_metrics import metricas

DIFICILES = config.PROJECT_ROOT / "evals" / "dificiles.jsonl"
RESULTS_DIR = config.PROJECT_ROOT / "evals" / "results"
STRATEGY = "seccion"
KS = (3, 5)
CONFIGS = ("base", "rewrite", "multi", "rerank")
TECNICAS = ("rewrite", "multi", "rerank")
SETS = ("golden", "dificil")

PAUSA_LLM = 4.5          # Gemini: 15 pedidos por minuto
PAUSA_VOYAGE = 21.0      # Voyage: 3 pedidos por minuto sin medio de pago (embeddings y rerank juntos)
ESPERA_CUOTA = 60.0

# Criterio (docs/decisiones.md, 2026-12-18)
MAX_P95_AGREGADO_S = 1.0
MAX_USD_MES = 10.0
CONSULTAS_POR_MES = 30_000


def log(mensaje: str) -> None:
    print(mensaje, file=sys.stderr, flush=True)


def leer(ruta: Path) -> list[dict]:
    return [json.loads(l) for l in ruta.read_text(encoding="utf-8").splitlines() if l.strip()] if ruta.exists() else []


def agregar(ruta: Path, fila: dict) -> None:
    with open(ruta, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(fila, ensure_ascii=False) + "\n")


# --------------------------------------------------------------------------- #
# Preguntas con sus etiquetas
# --------------------------------------------------------------------------- #
def cargar_preguntas(limite: int | None) -> list[dict]:
    """Golden con respuesta + set difícil, con las etiquetas de `seccion`. Una compuesta suma las piezas."""
    strategy_id = config.STRATEGIES[STRATEGY]
    golden = {p["id"]: p for p in runner.cargar_golden(None)}
    con_respuesta = [p for p in golden.values() if not p["fuera_de_base"]]
    salida = [{"id": p["id"], "set": "golden", "tipo": p["tipo"], "pregunta": p["pregunta"],
               "piezas": p["chunks_por_pieza"][strategy_id], "partidas": p["piezas_partidas"][strategy_id]}
              for p in con_respuesta[:limite]]
    dificiles = leer(DIFICILES)
    pendientes = [d["id"] for d in dificiles if d["revision"] != "ok"]
    if pendientes:
        raise SystemExit(f"Set difícil sin revisar: {', '.join(pendientes)}.")
    for d in dificiles[:limite] if limite else dificiles:
        piezas, partidas = [], []
        for origen in d["origen"]:
            o = golden[origen]
            partidas += [len(piezas) + i for i in o["piezas_partidas"][strategy_id]]
            piezas += o["chunks_por_pieza"][strategy_id]
        salida.append({"id": d["id"], "set": "dificil", "tipo": d["dificultad"], "pregunta": d["pregunta"],
                       "piezas": piezas, "partidas": partidas})
    return salida


# --------------------------------------------------------------------------- #
# Corrida: lo que cuesta llamadas externas queda guardado y se retoma
# --------------------------------------------------------------------------- #
def correr_llm(preguntas: list[dict], carpeta: Path) -> None:
    """Reescritura y variantes de cada pregunta (Gemini). Una falla no se guarda: se retoma."""
    ruta = carpeta / "consultas.jsonl"
    hechas = {f["id"] for f in leer(ruta)}
    for n, p in enumerate(preguntas, start=1):
        if p["id"] in hechas:
            continue
        r = consulta.reescribir(p["pregunta"])
        time.sleep(PAUSA_LLM)
        m = consulta.variantes(p["pregunta"])
        time.sleep(PAUSA_LLM)
        if r.llamada is None or m.llamada is None:
            log(f"   {p['id']}: SIN RESPUESTA del LLM (usar --resume)")
            continue
        agregar(ruta, {"id": p["id"], "reescrita": r.consultas[0], "respaldo_rewrite": r.respaldo,
                       "llamada_rewrite": r.llamada, "variantes": m.consultas, "respaldo_multi": m.respaldo,
                       "llamada_multi": m.llamada})
        log(f"   [llm] {n}/{len(preguntas)} {p['id']}")


def vectores(textos: list[str]) -> dict[str, list[float]]:
    """Todos los textos en una sola llamada a Voyage (los que ya están en la caché no se piden)."""
    unicos = list(dict.fromkeys(textos))
    r = embeddings.embeddear_con_cache(unicos, config.EMBEDDING["input_type_query"])
    return dict(zip(unicos, r.vectores))


def correr_rerank(preguntas: list[dict], carpeta: Path) -> None:
    ruta = carpeta / "rerank.jsonl"
    hechas = {f["id"] for f in leer(ruta)}
    faltan = [p for p in preguntas if p["id"] not in hechas]
    if not faltan:
        return
    coleccion = vector_store.abrir(config.STRATEGIES[STRATEGY])
    vec = vectores([p["pregunta"] for p in faltan])
    for n, p in enumerate(faltan, start=1):
        candidatos = vector_store.buscar(coleccion, vec[p["pregunta"]], config.CANDIDATES_N)
        for intento in range(3):
            try:
                r = reranker.reordenar(p["pregunta"], candidatos)
                break
            except voyageai.error.RateLimitError:
                log(f"      rerank: límite de Voyage, espero {ESPERA_CUOTA:.0f} s")
                time.sleep(ESPERA_CUOTA)
        else:
            log(f"   {p['id']}: SIN RESPUESTA del re-ranker (usar --resume)")
            continue
        agregar(ruta, {"id": p["id"], "ids": [c.id for c in r.chunks], "tokens": r.tokens, "latency_s": r.latency_s,
                       "model": r.model})
        log(f"   [rerank] {n}/{len(faltan)} {p['id']} {r.latency_s:.2f} s")
        time.sleep(PAUSA_VOYAGE)


def medir_embedding_extra(carpeta: Path) -> None:
    """Multi-query embeddea 4 textos en lugar de 1, en la misma llamada. ¿Cuánto más tarda?

    3 pares de llamadas reales (sin caché) con textos que no son de empleados.
    """
    ruta = carpeta / "latencia_embedding.json"
    if ruta.exists():
        return
    textos = ["¿Cuántos días de licencia corresponden?", "¿Qué requisitos tiene una factura?",
              "¿Cómo se pide un acceso?", "¿Dónde se reporta una falla?"]
    pares = []
    for i in range(3):
        sufijo = f" ({datetime.now():%H%M%S}{i})"   # evita que el proveedor reutilice nada
        uno = embeddings.embeddear([textos[0] + sufijo], config.EMBEDDING["input_type_query"]).latency_s
        time.sleep(PAUSA_VOYAGE)
        cuatro = embeddings.embeddear([t + sufijo for t in textos], config.EMBEDDING["input_type_query"]).latency_s
        time.sleep(PAUSA_VOYAGE)
        pares.append((uno, cuatro))
    extra = statistics.median(max(0.0, c - u) for u, c in pares)
    ruta.write_text(json.dumps({"pares_s": pares, "extra_mediana_s": round(extra, 3)}, indent=2), encoding="utf-8")
    log(f"   embedding de 4 textos contra 1: +{extra:.3f} s (mediana)")


# --------------------------------------------------------------------------- #
# Filas y resumen (se recalculan sin llamadas externas: búsquedas locales y caché)
# --------------------------------------------------------------------------- #
def armar_filas(preguntas: list[dict], carpeta: Path) -> list[dict]:
    llm = {f["id"]: f for f in leer(carpeta / "consultas.jsonl")}
    rr = {f["id"]: f for f in leer(carpeta / "rerank.jsonl")}
    completas = [p for p in preguntas if p["id"] in llm and p["id"] in rr]
    if len(completas) < len(preguntas):
        log(f"AVISO: {len(preguntas) - len(completas)} preguntas sin todas las configuraciones; se resumen las {len(completas)} completas.")
    coleccion = vector_store.abrir(config.STRATEGIES[STRATEGY])
    textos = [p["pregunta"] for p in completas] + [llm[p["id"]]["reescrita"] for p in completas]
    textos += [v for p in completas for v in llm[p["id"]]["variantes"]]
    vec = vectores(textos)
    precios = metrics.load_pricing()
    extra_emb = json.loads((carpeta / "latencia_embedding.json").read_text(encoding="utf-8"))["extra_mediana_s"]
    precio_emb = precios["models"][config.EMBEDDING["model"]]["input"]

    def costo(llamada: dict) -> float:
        return metrics.call_cost(llamada, precios) or 0.0

    filas = []
    for p in completas:
        c = llm[p["id"]]
        buscar = lambda texto, n: [r.id for r in vector_store.buscar(coleccion, vec[texto], n)]
        tokens_variantes = sum(embeddings.contar_tokens(v) for v in c["variantes"][1:])
        ids = {
            "base": buscar(p["pregunta"], max(KS)),
            "rewrite": buscar(c["reescrita"], max(KS)),
            "multi": [i for i, _ in lexical.fusion_rrf([buscar(v, config.CANDIDATES_N) for v in c["variantes"]],
                                                       k=config.RRF_K)][: max(KS)],
            "rerank": rr[p["id"]]["ids"][: max(KS)],
        }
        agregado = {
            "base": (0.0, 0.0),
            "rewrite": (c["llamada_rewrite"]["latency_s"], costo(c["llamada_rewrite"])),
            "multi": (c["llamada_multi"]["latency_s"] + extra_emb,
                      costo(c["llamada_multi"]) + tokens_variantes * precio_emb / 1_000_000),
            "rerank": (rr[p["id"]]["latency_s"],
                       metrics.call_cost({"model": rr[p["id"]]["model"], "prompt_tokens": rr[p["id"]]["tokens"],
                                          "completion_tokens": 0}, precios) or 0.0),
        }
        for nombre in CONFIGS:
            fila = {"id": p["id"], "set": p["set"], "tipo": p["tipo"], "config": nombre, "ids": ids[nombre],
                    "latencia_agregada_s": round(agregado[nombre][0], 3), "costo_agregado_usd": round(agregado[nombre][1], 8)}
            if nombre == "rewrite":
                fila.update(consulta=c["reescrita"], respaldo=c["respaldo_rewrite"])
            if nombre == "multi":
                fila.update(consultas=c["variantes"], respaldo=c["respaldo_multi"])
            for k in KS:
                fila[f"k{k}"] = metricas(ids[nombre], p["piezas"], p["partidas"], k)
            filas.append(fila)
    return filas


def _p(valores: list[float], q: float) -> float:
    ordenados = sorted(valores)
    return ordenados[min(len(ordenados) - 1, int(q * len(ordenados)))] if ordenados else 0.0


def resumir(filas: list[dict]) -> dict:
    r: dict = {"metricas": {}, "por_tipo": {}, "comparaciones": {}, "costo": {}, "decision": {}}
    for s in SETS:
        for c in CONFIGS:
            fs = [f for f in filas if f["set"] == s and f["config"] == c]
            if not fs:
                continue
            r["metricas"][f"{s} · {c}"] = {"n": len(fs), "recall@3": statistics.mean(f["k3"]["recall"] for f in fs),
                                         "recall@5": statistics.mean(f["k5"]["recall"] for f in fs),
                                         "mrr@5": statistics.mean(f["k5"]["rr"] for f in fs)}
            for t in sorted({f["tipo"] for f in fs}):
                ft = [f for f in fs if f["tipo"] == t]
                r["por_tipo"].setdefault(s, {}).setdefault(t, {})[c] = {
                    "n": len(ft), "recall@5": statistics.mean(f["k5"]["recall"] for f in ft),
                    "mrr@5": statistics.mean(f["k5"]["rr"] for f in ft)}
    for t in TECNICAS:
        for s in SETS:
            a = {f["id"]: f for f in filas if f["set"] == s and f["config"] == t}
            b = {f["id"]: f for f in filas if f["set"] == s and f["config"] == "base"}
            if not a:
                continue
            for nombre, valor in (("recall@5", lambda f: f["k5"]["recall"]), ("mrr@5", lambda f: f["k5"]["rr"]),
                                  ("recall@3", lambda f: f["k3"]["recall"])):
                comp = diferencia_pareada({i: valor(f) for i, f in a.items()}, {i: valor(f) for i, f in b.items()})
                comp["ruido"] = es_ruido(comp)
                comp["mejoran_ids"] = [i for i in a if valor(a[i]) > valor(b[i])]
                comp["empeoran_ids"] = [i for i in a if valor(a[i]) < valor(b[i])]
                r["comparaciones"][f"{t} · {s} · {nombre}"] = comp
        fs = [f for f in filas if f["config"] == t]
        lat = [f["latencia_agregada_s"] for f in fs]
        por_consulta = statistics.mean(f["costo_agregado_usd"] for f in fs)
        r["costo"][t] = {"p50_s": _p(lat, 0.5), "p95_s": _p(lat, 0.95), "usd_consulta": por_consulta,
                         "usd_mes": por_consulta * CONSULTAS_POR_MES,
                         "respaldos": sum(bool(f.get("respaldo")) for f in fs)}
        gana = lambda m: (lambda c: c and c["diferencia"] > 0 and not c["ruido"])(r["comparaciones"].get(f"{t} · dificil · {m}"))
        pierde = lambda m: (lambda c: c and c["diferencia"] < 0 and not c["ruido"])(r["comparaciones"].get(f"{t} · golden · {m}"))
        calidad = (gana("recall@5") or gana("mrr@5")) and not (pierde("recall@5") or pierde("mrr@5"))
        latencia = r["costo"][t]["p95_s"] <= MAX_P95_AGREGADO_S
        plata = r["costo"][t]["usd_mes"] <= MAX_USD_MES
        r["decision"][t] = {"calidad": bool(calidad), "latencia": latencia, "costo": plata,
                            "adoptar": bool(calidad and latencia and plata)}
    a3 = {f["id"]: f["k3"]["recall"] for f in filas if f["config"] == "rerank"}
    b5 = {f["id"]: f["k5"]["recall"] for f in filas if f["config"] == "base"}
    if a3:
        r["rerank_k3_contra_base_k5"] = {s: diferencia_pareada({i: a3[i] for i in a3 if i in ids},
                                                               {i: b5[i] for i in a3 if i in ids})
                                         for s in SETS
                                         for ids in [{f["id"] for f in filas if f["set"] == s}]}
    return r


def a_markdown(r: dict, nombre: str) -> str:
    f3 = lambda x: f"{x:.3f}"
    L = [f"# Evals de técnicas (fase 9) — corrida {nombre}", "",
         "`seccion`, búsqueda vectorial. Criterio escrito antes de medir: docs/decisiones.md (2026-12-18).", "",
         "## Métricas", "", "| Set · configuración | n | recall@3 | recall@5 | MRR@5 |", "|---|---|---|---|---|"]
    for k, m in r["metricas"].items():
        L.append(f"| {k} | {m['n']} | {f3(m['recall@3'])} | {f3(m['recall@5'])} | {f3(m['mrr@5'])} |")
    L += ["", "## Contra `base` (bootstrap pareado; ruido = 1 pregunta o menos, o IC con el 0)", "",
          "| Técnica · set · métrica | Δ (preguntas) | IC 95 % | mejoran | empeoran | ¿ruido? |", "|---|---|---|---|---|---|"]
    for k, c in r["comparaciones"].items():
        L.append(f"| {k} | {c['diferencia_preguntas']:+.2f} | [{c['ic95'][0]:+.3f}, {c['ic95'][1]:+.3f}] | "
                 f"{', '.join(c['mejoran_ids']) or '—'} | {', '.join(c['empeoran_ids']) or '—'} | {'sí' if c['ruido'] else 'no'} |")
    L += ["", "## Por tipo (set difícil): recall@5 · MRR@5", "", "| Tipo | " + " | ".join(CONFIGS) + " |",
          "|---|" + "---|" * len(CONFIGS)]
    for t, cs in r["por_tipo"].get("dificil", {}).items():
        n = next(iter(cs.values()))["n"]
        L.append(f"| {t} (n={n}) | " + " | ".join(f"{cs[c]['recall@5']:.2f} · {cs[c]['mrr@5']:.2f}" if c in cs else "—"
                                                    for c in CONFIGS) + " |")
    L += ["", "## Costo y latencia agregados (sobre la búsqueda base)", "",
          "| Técnica | p50 (s) | p95 (s) | USD por consulta | USD por mes (30.000) | respaldos |", "|---|---|---|---|---|---|"]
    for t, c in r["costo"].items():
        L.append(f"| {t} | {c['p50_s']:.2f} | {c['p95_s']:.2f} | {c['usd_consulta']:.7f} | {c['usd_mes']:.2f} | {c['respaldos']} |")
    L += ["", "## Decisión según el criterio", "", "| Técnica | calidad | latencia | costo | ¿adoptar? |", "|---|---|---|---|---|"]
    for t, d in r["decision"].items():
        si = lambda x: "✅" if x else "❌"
        L.append(f"| {t} | {si(d['calidad'])} | {si(d['latencia'])} | {si(d['costo'])} | **{'sí' if d['adoptar'] else 'no'}** |")
    if "rerank_k3_contra_base_k5" in r:
        L += ["", "**Lectura aparte:** recall@3 de `rerank` contra recall@5 de `base`: " + "; ".join(
            f"{s}: {c['diferencia_preguntas']:+.2f} preguntas" for s, c in r["rerank_k3_contra_base_k5"].items()) + "."]
    return "\n".join(L) + "\n"


def escribir_resumen(carpeta: Path, preguntas: list[dict]) -> dict:
    filas = armar_filas(preguntas, carpeta)
    with open(carpeta / "rows.jsonl", "w", encoding="utf-8", newline="\n") as f:
        for fila in filas:
            f.write(json.dumps(fila, ensure_ascii=False) + "\n")
    r = resumir(filas)
    (carpeta / "summary.json").write_text(json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    (carpeta / "summary.md").write_text(a_markdown(r, carpeta.name), encoding="utf-8", newline="\n")
    return r


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--resume", type=Path)
    parser.add_argument("--summary", type=Path)
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    preguntas = cargar_preguntas(args.limit)
    if args.summary:
        escribir_resumen(args.summary, preguntas)
        print(args.summary / "summary.md")
        return 0
    carpeta = args.resume or RESULTS_DIR / f"{datetime.now():%Y%m%d_%H%M%S}_tecnicas"
    carpeta.mkdir(parents=True, exist_ok=True)
    log(f"Corrida: {carpeta} · {len(preguntas)} preguntas")
    correr_llm(preguntas, carpeta)
    correr_rerank(preguntas, carpeta)
    medir_embedding_extra(carpeta)
    escribir_resumen(carpeta, preguntas)
    print((carpeta / "summary.md").read_text(encoding="utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
