"""Fase 9: ¿`rerank` con k=3 responde igual o mejor que `base` con k=5? (generación, L5).

    python -m evals.run_rerank_k3                       # corrida nueva
    python -m evals.run_rerank_k3 --limit 2             # prueba rápida
    python -m evals.run_rerank_k3 --resume  evals/results/<carpeta>
    python -m evals.run_rerank_k3 --summary evals/results/<carpeta>

Diseño y criterio en docs/decisiones.md (2026-12-18, escrito antes de generar):
- base:    seccion · vector · k=5 (producción).
- rerank3: los CANDIDATES_N candidatos vectoriales reordenados por rerank-2.5, cortados en 3.
- Golden (36, con las fuera de base) + set difícil (24). Generador gemini fijo y jueces de la fase 6
  (evals/generation.py): mismas métricas, misma vara.
- El pipeline no se toca: solo se reemplaza el paso de retrieval. rerank3 usa el orden guardado
  en la corrida de retrieval de la fase 9 (rerank.jsonl), con su latencia medida.
"""

import argparse
import json
import shutil
import statistics
import sys
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from unittest import mock

import voyageai

from evals import generation
from evals.bootstrap import diferencia_pareada, es_ruido
from evals.generation import PAUSA_S, GENERADOR, juzgar, puntuar
from evals.judges import correctitud, faithfulness
from evals.retrieval_metrics import metricas
from evals.runner import RESULTS_DIR, cargar_golden
from src import config, embeddings, metrics, reranker, retriever, vector_store
from src.generator import citas_en_texto
from src.pipeline import PipelineError, ServicioNoDisponibleError, run

STRATEGY = "seccion"
CONFIGS = {"base": 5, "rerank3": 3}
DIFICILES = config.PROJECT_ROOT / "evals" / "dificiles.jsonl"
RETRIEVAL_FASE9 = RESULTS_DIR / "20261218_003623_tecnicas"
PAUSA_VOYAGE, ESPERA_CUOTA = 21.0, 65.0
ESPERA_SIN_SERVICIO_S, REINTENTOS_SIN_SERVICIO = 60, 3
# Criterio (docs/decisiones.md, 2026-12-18)
MAX_P95_AGREGADO_S, MAX_USD_MES, CONSULTAS_POR_MES = 1.0, 10.0, 30_000


def log(mensaje: str) -> None:
    print(mensaje, file=sys.stderr, flush=True)


def leer(ruta: Path) -> list[dict]:
    return [json.loads(l) for l in ruta.read_text(encoding="utf-8").splitlines() if l.strip()] if ruta.exists() else []


def agregar(ruta: Path, fila: dict) -> None:
    with open(ruta, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(fila, ensure_ascii=False) + "\n")


# --------------------------------------------------------------------------- #
# Preguntas: el golden tal cual; las difíciles heredan las etiquetas de su origen
# --------------------------------------------------------------------------- #
def cargar_preguntas(limite: int | None) -> list[dict]:
    sid = config.STRATEGIES[STRATEGY]
    golden = cargar_golden(None)
    por_id = {p["id"]: p for p in golden}
    salida = [{**p, "set": "golden"} for p in golden]
    dificiles = leer(DIFICILES)
    if pendientes := [d["id"] for d in dificiles if d["revision"] != "ok"]:
        raise SystemExit(f"Set difícil sin revisar: {', '.join(pendientes)}.")
    for d in dificiles:
        origen = [por_id[o] for o in d["origen"]]
        piezas, partidas = [], []
        for o in origen:
            partidas += [len(piezas) + i for i in o["piezas_partidas"][sid]]
            piezas += o["chunks_por_pieza"][sid]
        salida.append({
            "id": d["id"], "set": "dificil", "tipo": d["dificultad"], "pregunta": d["pregunta"], "fuera_de_base": False,
            "respuesta_referencia": " ".join(o["respuesta_referencia"] for o in origen),
            "hechos_clave": [h for o in origen for h in o["hechos_clave"]],
            "chunks_esperados": {sid: list(dict.fromkeys(c for o in origen for c in o["chunks_esperados"][sid]))},
            "chunks_por_pieza": {sid: piezas}, "piezas_partidas": {sid: partidas},
        })
    if limite:
        salida = [p for s in ("golden", "dificil") for p in [q for q in salida if q["set"] == s][:limite]]
    return salida


# --------------------------------------------------------------------------- #
# Orden del re-ranker: el de la corrida de retrieval; las que faltan se piden ahora
# --------------------------------------------------------------------------- #
def completar_rerank(preguntas: list[dict], carpeta: Path) -> dict[str, dict]:
    ruta = carpeta / "rerank.jsonl"
    if not ruta.exists():
        shutil.copy(RETRIEVAL_FASE9 / "rerank.jsonl", ruta)
    hechas = {f["id"] for f in leer(ruta)}
    faltan = [p for p in preguntas if p["id"] not in hechas]
    if faltan:
        coleccion = vector_store.abrir(config.STRATEGIES[STRATEGY])
        r = embeddings.embeddear_con_cache([p["pregunta"] for p in faltan], config.EMBEDDING["input_type_query"])
        time.sleep(PAUSA_VOYAGE)
        for p, vector in zip(faltan, r.vectores):
            candidatos = vector_store.buscar(coleccion, vector, config.CANDIDATES_N)
            for _ in range(3):
                try:
                    rr = reranker.reordenar(p["pregunta"], candidatos)
                    break
                except voyageai.error.RateLimitError:
                    log(f"      rerank: límite de Voyage, espero {ESPERA_CUOTA:.0f} s")
                    time.sleep(ESPERA_CUOTA)
            else:
                raise SystemExit(f"{p['id']}: el re-ranker no respondió (usar --resume)")
            agregar(ruta, {"id": p["id"], "ids": [c.id for c in rr.chunks], "tokens": rr.tokens,
                           "latency_s": rr.latency_s, "model": rr.model})
            log(f"   [rerank] {p['id']} {rr.latency_s:.2f} s")
            time.sleep(PAUSA_VOYAGE)
    return {f["id"]: f for f in leer(ruta)}


@contextmanager
def retrieval_reordenado(orden: list[str], latencia_s: float, k: int):
    """Reemplaza el paso de retrieval del pipeline por el orden del re-ranker, cortado en k."""
    sid = config.STRATEGIES[STRATEGY]
    chunks = {c.id: c for c in vector_store.todos(vector_store.abrir(sid))}

    def recuperar(pregunta, strategy, mode, top_k, usar_cache):
        return retriever.Recuperacion(chunks=[chunks[i] for i in orden[:k]], strategy_id=sid, mode="rerank",
                                      top_k=k, embedding_model=config.EMBEDDING["model"], embedding_tokens=0,
                                      latency_s=latencia_s)

    with mock.patch("src.pipeline.retriever.recuperar", recuperar):
        yield


# --------------------------------------------------------------------------- #
# Una pregunta × configuración (mismas filas que evals/generation.py)
# --------------------------------------------------------------------------- #
def generar(p: dict, nombre: str, rerank: dict) -> dict:
    k, sid = CONFIGS[nombre], config.STRATEGIES[STRATEGY]
    fila = {"id": p["id"], "set": p["set"], "tipo": p["tipo"], "fuera_de_base": p["fuera_de_base"], "config": nombre,
            "strategy": STRATEGY, "strategy_id": sid, "mode": "vector", "top_k": k}
    for intento in range(1, REINTENTOS_SIN_SERVICIO + 2):
        try:
            if nombre == "base":
                r = run(p["pregunta"], strategy=STRATEGY, mode="vector", top_k=k, providers=[GENERADOR], usar_cache=True)
            else:
                with retrieval_reordenado(rerank["ids"], rerank["latency_s"], k):
                    r = run(p["pregunta"], strategy=STRATEGY, mode="vector", top_k=k, providers=[GENERADOR])
            break
        except ServicioNoDisponibleError as error:
            if intento > REINTENTOS_SIN_SERVICIO:
                return {**fila, "status": "servicio_no_disponible", "error": str(error), "calls": error.calls}
            log(f"   {p['id']}: sin respuesta, espero {ESPERA_SIN_SERVICIO_S} s ({intento}/{REINTENTOS_SIN_SERVICIO})")
            time.sleep(ESPERA_SIN_SERVICIO_S)
        except PipelineError as error:
            return {**fila, "status": type(error).__name__, "error": str(error), "calls": error.calls}

    ids = [c.id for c in r.retrieval.chunks]
    fila.update({
        "status": "ok", "provider": r.provider, "model": r.model, "answer": r.output.system_answer,
        "abstained": r.abstained, "ids_recuperados": ids, "citados": citas_en_texto(r.output.system_answer),
        "chunks_citados": [[c.chunk_id, c.content] for c in r.output.chunks_related],
        "validation_retries": r.validation_retries,
        "llamadas_citas_invalidas": sum(c["outcome"] == "invalid_citations" for c in r.calls),
        "llamadas_schema_invalido": sum(c["outcome"] == "invalid" for c in r.calls),
        "prompt_tokens": sum(c["prompt_tokens"] for c in r.calls),
        "calls": r.calls, "gen_cost_usd": generation._costo(r.calls),
        "latency_s": {"retrieval": r.retrieval.latency_s, "generation": r.generation_latency_s,
                      "total": r.retrieval.latency_s + r.generation_latency_s},
    })
    if not p["fuera_de_base"]:
        fila["recall"] = metricas(ids, p["chunks_por_pieza"][sid], p["piezas_partidas"][sid], k)["recall"]
    return fila


def correr(preguntas: list[dict], carpeta: Path) -> None:
    rerank = completar_rerank(preguntas, carpeta)
    ruta = carpeta / "rows.jsonl"
    hechas = {(f["config"], f["id"]) for f in leer(ruta) if f["status"] == "ok"}
    if hechas:
        log(f"Retomando: {len(hechas)} filas ok ya guardadas.")
    embeddings.embeddear_con_cache([p["pregunta"] for p in preguntas], config.EMBEDDING["input_type_query"])
    # Las dos configuraciones de cada pregunta seguidas: si la corrida se corta, lo hecho queda pareado.
    for n, p in enumerate(preguntas, start=1):
        for nombre in CONFIGS:
            if (nombre, p["id"]) in hechas:
                continue
            fila = generar(p, nombre, rerank.get(p["id"]))
            time.sleep(PAUSA_S[GENERADOR])
            fila = juzgar(fila, p)
            agregar(ruta, fila)
            log(f"[{n}/{len(preguntas)}] {nombre} · {p['id']}: {fila['status']}" + (
                f" · abst={fila['abstained']} · faith={faithfulness(fila['juicios']['faithfulness'])}"
                f" · corr={correctitud(fila['juicios']['correctness'])}" if fila["status"] == "ok" else ""))


# --------------------------------------------------------------------------- #
# Resumen (sin llamadas externas)
# --------------------------------------------------------------------------- #
def _p(valores: list[float], q: float) -> float | None:
    ordenados = sorted(valores)
    return ordenados[min(len(ordenados) - 1, int(q * len(ordenados)))] if ordenados else None


def _media(valores) -> float | None:
    valores = [v for v in valores if v is not None]
    return statistics.mean(valores) if valores else None


def resumir(preguntas: list[dict], carpeta: Path) -> dict:
    por_id = {p["id"]: p for p in preguntas}
    filas = {}
    for f in leer(carpeta / "rows.jsonl"):
        filas[(f["config"], f["id"])] = f
    pts = {clave: puntuar(f, por_id[f["id"]]) for clave, f in filas.items() if f["id"] in por_id}
    rerank = {f["id"]: f for f in leer(carpeta / "rerank.jsonl")}
    precios = metrics.load_pricing()
    r: dict = {"metricas": {}, "comparaciones": {}, "cambios": {}, "costo_latencia": {}, "decision": {}}

    grupos = {"golden": lambda p: p["set"] == "golden" and not p["fuera_de_base"],
              "dificil": lambda p: p["set"] == "dificil"}
    for s, en in grupos.items():
        for c in CONFIGS:
            m = [pts[(c, i)] for i, p in por_id.items() if en(p) and (c, i) in pts and not pts[(c, i)].get("error")]
            hechos = [x["hechos"] for x in m]
            r["metricas"][f"{s} · {c}"] = {
                "n": len(m), "recall": _media(x["recall"] for x in m),
                "correctitud": _media(x["correctitud"] for x in m), "faithfulness": _media(x["faithfulness"] for x in m),
                "hechos_clave": sum(h[0] for h in hechos) / max(1, sum(h[1] for h in hechos)),
                "citas_pertinentes": _media(x["citas_pertinentes"] for x in m),
                "abstencion_indebida": sum(x["abstencion_indebida"] for x in m),
                "errores": sum((c, i) in pts and pts[(c, i)].get("error", False) for i, p in por_id.items() if en(p))}
        for metrica in ("correctitud", "faithfulness"):
            ids = [i for i, p in por_id.items() if en(p) and all((c, i) in pts and not pts[(c, i)].get("error")
                                                                  and pts[(c, i)][metrica] is not None for c in CONFIGS)]
            if not ids:
                continue
            a = {i: pts[("rerank3", i)][metrica] for i in ids}
            b = {i: pts[("base", i)][metrica] for i in ids}
            comp = diferencia_pareada(a, b)
            comp.update(n=len(ids), ruido=es_ruido(comp), mejoran_ids=[i for i in ids if a[i] > b[i]],
                        empeoran_ids=[i for i in ids if a[i] < b[i]])
            r["comparaciones"][f"{s} · {metrica}"] = comp

    fuera = [i for i, p in por_id.items() if p["fuera_de_base"]]
    r["abstencion"] = {c: {"correcta": sum(bool(pts.get((c, i), {}).get("abstencion_correcta")) for i in fuera),
                           "n": len(fuera),
                           "no_se_abstuvo": [i for i in fuera if not pts.get((c, i), {}).get("abstencion_correcta")]}
                       for c in CONFIGS}

    for c in CONFIGS:
        ok = [f for (cc, _), f in filas.items() if cc == c and f["status"] == "ok"]
        total = [f["latency_s"]["total"] for f in ok]
        gen = _media(f["gen_cost_usd"] for f in ok)
        rr_usd = 0.0
        if c == "rerank3":
            rr_usd = _media(metrics.call_cost({"model": rerank[f["id"]]["model"], "prompt_tokens": rerank[f["id"]]["tokens"],
                                               "completion_tokens": 0}, precios) for f in ok)
        r["costo_latencia"][c] = {
            "prompt_tokens": _media(f["prompt_tokens"] for f in ok), "usd_generacion": gen, "usd_rerank": rr_usd,
            "usd_total": (gen or 0) + rr_usd, "p50_total_s": _p(total, 0.5), "p95_total_s": _p(total, 0.95),
            "p95_generacion_s": _p([f["latency_s"]["generation"] for f in ok], 0.95),
            "reintentos": sum(f["validation_retries"] for f in ok),
            "citas_invalidas": sum(f["llamadas_citas_invalidas"] for f in ok),
            "modelos": sorted({f"{f['provider']}:{f['model']}" for f in ok})}

    cl = r["costo_latencia"]
    if all(cl[c]["p95_total_s"] is not None for c in CONFIGS):
        delta_usd_mes = (cl["rerank3"]["usd_total"] - cl["base"]["usd_total"]) * CONSULTAS_POR_MES
        # El re-ranking es lo que se agrega; la generación varía segundos entre llamadas (prueba de humo).
        delta_p95 = _p([rerank[f["id"]]["latency_s"] for (cc, _), f in filas.items() if cc == "rerank3" and f["status"] == "ok"], 0.95)
        empeora = lambda comp: comp["diferencia"] < 0 and not comp["ruido"]
        no_empeora = not any(empeora(c) for c in r["comparaciones"].values())
        ab = r["abstencion"]
        abst_ok = (ab["rerank3"]["correcta"] >= ab["base"]["correcta"]
                   and sum(r["metricas"][f"{s} · rerank3"]["abstencion_indebida"] for s in grupos)
                   <= sum(r["metricas"][f"{s} · base"]["abstencion_indebida"] for s in grupos))
        mejoran = sum(len(r["comparaciones"][f"{s} · correctitud"]["mejoran_ids"]) for s in grupos)
        empeoran = sum(len(r["comparaciones"][f"{s} · correctitud"]["empeoran_ids"]) for s in grupos)
        r["decision"] = {
            "no_empeora": no_empeora and abst_ok, "ganancia": mejoran > empeoran, "mejoran": mejoran, "empeoran": empeoran,
            "latencia": delta_p95 <= MAX_P95_AGREGADO_S, "delta_p95_s": delta_p95,
            "costo": delta_usd_mes <= MAX_USD_MES, "delta_usd_mes": delta_usd_mes}
        r["decision"]["adoptar"] = all(r["decision"][x] for x in ("no_empeora", "ganancia", "latencia", "costo"))
    return r


def a_markdown(r: dict, nombre: str) -> str:
    f3 = lambda x: "—" if x is None else f"{x:.3f}"
    L = [f"# rerank · k=3 contra base · k=5 en generación (fase 9) — corrida {nombre}", "",
         "Generador gemini fijo, jueces de la fase 6. Criterio escrito antes de generar: docs/decisiones.md (2026-12-18).", "",
         "| Set · config | n | recall | correctitud | faithfulness | hechos clave | citas pertinentes | abst. indebida | errores |",
         "|---|---|---|---|---|---|---|---|---|"]
    for k, m in r["metricas"].items():
        L.append(f"| {k} | {m['n']} | {f3(m['recall'])} | {f3(m['correctitud'])} | {f3(m['faithfulness'])} | "
                 f"{m['hechos_clave']:.1%} | {f3(m['citas_pertinentes'])} | {m['abstencion_indebida']} | {m['errores']} |")
    L += ["", "**Abstención correcta (fuera de base):** " + "; ".join(
        f"{c} {a['correcta']}/{a['n']}" + (f" (no: {', '.join(a['no_se_abstuvo'])})" if a["no_se_abstuvo"] else "")
        for c, a in r["abstencion"].items()), "",
        "## rerank3 − base (bootstrap pareado; ruido = 1 pregunta o menos, o IC con el 0)", "",
        "| Set · métrica | n | Δ (preguntas) | IC 95 % | mejoran | empeoran | ¿ruido? |", "|---|---|---|---|---|---|---|"]
    for k, c in r["comparaciones"].items():
        L.append(f"| {k} | {c['n']} | {c['diferencia_preguntas']:+.2f} | [{c['ic95'][0]:+.3f}, {c['ic95'][1]:+.3f}] | "
                 f"{', '.join(c['mejoran_ids']) or '—'} | {', '.join(c['empeoran_ids']) or '—'} | {'sí' if c['ruido'] else 'no'} |")
    L += ["", "## Costo y latencia por consulta", "",
          "| Config | tokens de prompt | USD generación | USD rerank | USD total | total p50 / p95 (s) | generación p95 (s) | reintentos (citas) | modelos |",
          "|---|---|---|---|---|---|---|---|---|"]
    for c, x in r["costo_latencia"].items():
        L.append(f"| {c} | {x['prompt_tokens']:.0f} | {x['usd_generacion']:.6f} | {x['usd_rerank']:.6f} | {x['usd_total']:.6f} | "
                 f"{x['p50_total_s']:.2f} / {x['p95_total_s']:.2f} | {x['p95_generacion_s']:.2f} | "
                 f"{x['reintentos']} ({x['citas_invalidas']}) | {', '.join(x['modelos'])} |")
    d = r.get("decision")
    if d:
        si = lambda x: "✅" if x else "❌"
        L += ["", "## Decisión según el criterio", "",
              f"- No empeora (calidad y abstención): {si(d['no_empeora'])}",
              f"- Ganancia visible (correctitud, mejoran > empeoran): {si(d['ganancia'])} ({d['mejoran']} contra {d['empeoran']})",
              f"- Latencia (re-ranking p95 ≤ {MAX_P95_AGREGADO_S} s): {si(d['latencia'])} ({d['delta_p95_s']:+.2f} s)",
              f"- Costo (Δ neto ≤ USD {MAX_USD_MES:.0f} por mes): {si(d['costo'])} (USD {d['delta_usd_mes']:+.2f} por mes)",
              f"- **¿Adoptar `rerank · k=3`? {'sí' if d['adoptar'] else 'no'}**"]
    return "\n".join(L) + "\n"


def escribir_resumen(preguntas: list[dict], carpeta: Path) -> None:
    r = resumir(preguntas, carpeta)
    (carpeta / "summary.json").write_text(json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    (carpeta / "summary.md").write_text(a_markdown(r, carpeta.name), encoding="utf-8", newline="\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--resume", type=Path)
    parser.add_argument("--summary", type=Path)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--carpeta", type=Path, help="carpeta de salida (para pruebas)")
    args = parser.parse_args()
    preguntas = cargar_preguntas(args.limit)
    if args.summary:
        escribir_resumen(preguntas, args.summary)
        print(args.summary / "summary.md")
        return 0
    carpeta = args.resume or args.carpeta or RESULTS_DIR / f"{datetime.now():%Y%m%d_%H%M%S}_rerank_k3"
    carpeta.mkdir(parents=True, exist_ok=True)
    log(f"Corrida: {carpeta} · {len(preguntas)} preguntas × {len(CONFIGS)} configuraciones")
    correr(preguntas, carpeta)
    escribir_resumen(preguntas, carpeta)
    print(carpeta / "summary.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
