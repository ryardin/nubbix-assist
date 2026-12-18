"""Suite de evals de Nubbix Assist, por etapas (L5: separar retrieval de generación).

    python -m evals.runner --stage retrieval              # corre la grilla y escribe la carpeta
    python -m evals.runner --stage retrieval --limit 5    # prueba rápida con 5 preguntas
    python -m evals.runner --summary evals/results/<carpeta>   # recalcula desde rows.jsonl (L5: caché)
    python -m evals.runner --stage generation             # fase 6: ver evals/generation.py

Etapa retrieval (sin LLM): {fijo, seccion} × {vector, bm25, hybrid} × k ∈ {3, 5} sobre las preguntas
con respuesta del golden. Las preguntas se embeddean en una sola request (caché de embeddings).

Salida en evals/results/<fecha_hora>_retrieval/:
    rows.jsonl                  una línea por pregunta × estrategia × modo (ids recuperados y métricas)
    summary.json / summary.md   global, por tipo, "¿es ruido?" contra la línea base y la decisión
"""

import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path

from evals import bootstrap, generation, label_chunks
from evals.retrieval_metrics import metricas
from ingest.loader import cargar_corpus
from src import config, embeddings
from src.retriever import recuperar

RESULTS_DIR = config.PROJECT_ROOT / "evals" / "results"
KS = (3, 5)
BASE = ("seccion", "vector", 5)          # Línea base del "¿es ruido?" (criterio de la fase 5)
METRICAS = ("precision", "recall", "hit", "rr")
# La grilla de la fase 5: los tres buscadores. El re-ranker se mide aparte (evals/run_tecnicas.py).
MODOS = ("vector", "bm25", "hybrid")


def log(mensaje: str) -> None:
    print(mensaje, file=sys.stderr, flush=True)


def cargar_golden(limit: int | None) -> list[dict]:
    """Golden con etiquetas al día: si el índice cambió desde el último label_chunks, se corta."""
    preguntas = label_chunks.cargar(label_chunks.DATASET)
    docs = {d.source: d.texto for d in cargar_corpus()}
    errores = label_chunks.validar_forma(preguntas, {s: label_chunks.normalizar(t) for s, t in docs.items()})
    distintos, _ = label_chunks.derivar([dict(p) for p in preguntas], docs)
    if errores or distintos:
        raise SystemExit("El golden no está al día con el índice: correr `python -m evals.label_chunks --write`.")
    pendientes = [p["id"] for p in preguntas if p["revision"] != "ok"]
    if pendientes:
        log(f"AVISO: {len(pendientes)} de {len(preguntas)} preguntas sin revisión humana: resultados PROVISORIOS.")
    return preguntas[:limit] if limit else preguntas


# --------------------------------------------------------------------------- #
# Corrida
# --------------------------------------------------------------------------- #
def correr_retrieval(preguntas: list[dict], carpeta: Path) -> None:
    con_respuesta = [p for p in preguntas if not p["fuera_de_base"]]
    # Una sola request a Voyage para todas las preguntas (3 RPM sin medio de pago).
    embeddings.embeddear_con_cache([p["pregunta"] for p in preguntas], config.EMBEDDING["input_type_query"])
    with (carpeta / "rows.jsonl").open("w", encoding="utf-8", newline="\n") as f:
        for strategy, strategy_id in config.STRATEGIES.items():
            for mode in MODOS:
                log(f"retrieval: {strategy} · {mode}")
                for p in con_respuesta:
                    inicio = time.perf_counter()
                    rec = recuperar(p["pregunta"], strategy=strategy, mode=mode, top_k=max(KS), usar_cache=True)
                    latencia = time.perf_counter() - inicio
                    ids = [c.id for c in rec.chunks]
                    tokens = [c.metadatos.get("n_tokens", 0) for c in rec.chunks]
                    fila = {"id": p["id"], "tipo": p["tipo"], "strategy": strategy, "strategy_id": strategy_id,
                            "mode": mode, "ids": ids, "latency_s": round(latencia, 4),
                            "revision": p["revision"]}
                    for k in KS:
                        m = metricas(ids, p["chunks_por_pieza"][strategy_id], p["piezas_partidas"][strategy_id], k)
                        fila[f"k{k}"] = {**m, "tokens_contexto": sum(tokens[:k])}
                    f.write(json.dumps(fila, ensure_ascii=False) + "\n")


# --------------------------------------------------------------------------- #
# Resumen (se puede recalcular desde rows.jsonl sin volver a correr)
# --------------------------------------------------------------------------- #
def _percentil(valores: list[float], q: float) -> float:
    ordenados = sorted(valores)
    return ordenados[min(len(ordenados) - 1, int(q * len(ordenados)))]


def _promedios(filas: list[dict], k: int) -> dict:
    n = len(filas)
    out = {m: sum(float(f[f"k{k}"][m]) for f in filas) / n for m in METRICAS}
    out["mrr"] = out.pop("rr")
    out["tokens_contexto"] = sum(f[f"k{k}"]["tokens_contexto"] for f in filas) / n
    out["n"] = n
    return out


def _por_pregunta(filas, strategy, mode, k, metrica) -> dict[str, float]:
    return {f["id"]: f[f"k{k}"][metrica] for f in filas if f["strategy"] == strategy and f["mode"] == mode}


def resumir(filas: list[dict]) -> dict:
    configs = sorted({(f["strategy"], f["mode"]) for f in filas})
    tipos = sorted({f["tipo"] for f in filas})
    globales, por_tipo, latencias = {}, {}, {}
    for strategy, mode in configs:
        sub = [f for f in filas if f["strategy"] == strategy and f["mode"] == mode]
        lat = [f["latency_s"] for f in sub]
        latencias[f"{strategy}|{mode}"] = {"p50": _percentil(lat, 0.5), "p95": _percentil(lat, 0.95)}
        for k in KS:
            globales[f"{strategy}|{mode}|{k}"] = _promedios(sub, k)
            for tipo in tipos:
                st = [f for f in sub if f["tipo"] == tipo]
                por_tipo[f"{strategy}|{mode}|{k}|{tipo}"] = _promedios(st, k)

    comparaciones = {}
    bs, bm, bk = BASE
    for strategy, mode in configs:
        for k in KS:
            if (strategy, mode, k) == BASE:
                continue
            comp = {}
            for metrica in ("recall", "rr"):
                comp[metrica] = bootstrap.diferencia_pareada(_por_pregunta(filas, strategy, mode, k, metrica),
                                                             _por_pregunta(filas, bs, bm, bk, metrica))
            comp["hit_mcnemar"] = bootstrap.mcnemar(_por_pregunta(filas, strategy, mode, k, "hit"),
                                                    _por_pregunta(filas, bs, bm, bk, "hit"))
            comparaciones[f"{strategy}|{mode}|{k}"] = comp

    fallas = {}
    for strategy, mode in configs:
        sub = [f for f in filas if f["strategy"] == strategy and f["mode"] == mode]
        fallas[f"{strategy}|{mode}"] = {
            "recall@3<1": [f["id"] for f in sub if f["k3"]["recall"] < 1],
            "recall@5<1": [f["id"] for f in sub if f["k5"]["recall"] < 1],
            "no_primero@5": [f["id"] for f in sub if 0 < f["k5"]["rr"] < 1],
        }

    resumen = {"preguntas": len({f["id"] for f in filas}),
               "sin_revision": len({f["id"] for f in filas if f.get("revision") != "ok"}),
               "base": "|".join(map(str, BASE)), "globales": globales, "por_tipo": por_tipo,
               "latencias": latencias, "comparaciones": comparaciones, "fallas": fallas}
    resumen["decision"] = decidir(filas, resumen)
    return resumen


def decidir(filas: list[dict], resumen: dict) -> dict:
    """Aplica el criterio escrito antes de correr (docs/decisiones.md, fase 5)."""
    g, motivos = resumen["globales"], []
    estrategias = sorted({f["strategy"] for f in filas})
    tipos = sorted({f["tipo"] for f in filas})

    def clave(s, m, k=5):
        return f"{s}|{m}|{k}"

    # 1-2. Mejor modo de cada estrategia por recall@5 (desempate: MRR, después vector), y estrategias entre sí.
    orden_modo = {"vector": 0, "hybrid": 1, "bm25": 2}
    mejor = {s: max(MODOS, key=lambda m: (g[clave(s, m)]["recall"], g[clave(s, m)]["mrr"], -orden_modo[m]))
             for s in estrategias}
    if len(estrategias) == 2:
        a, b = estrategias
        rec = bootstrap.diferencia_pareada(_por_pregunta(filas, a, mejor[a], 5, "recall"),
                                           _por_pregunta(filas, b, mejor[b], 5, "recall"))
        if not bootstrap.es_ruido(rec):
            ganadora = a if rec["diferencia"] > 0 else b
            motivos.append(f"Estrategia: {ganadora} por recall@5 ({abs(rec['diferencia_preguntas']):.1f} preguntas "
                           f"de ventaja; IC95 de {a} − {b}: [{rec['ic95'][0]:+.3f}, {rec['ic95'][1]:+.3f}]).")
        else:
            rr = bootstrap.diferencia_pareada(_por_pregunta(filas, a, mejor[a], 5, "rr"),
                                              _por_pregunta(filas, b, mejor[b], 5, "rr"))
            ta, tb = g[clave(a, mejor[a])]["tokens_contexto"], g[clave(b, mejor[b])]["tokens_contexto"]
            if not bootstrap.es_ruido(rr):
                ganadora = a if rr["diferencia"] > 0 else b
                motivos.append(f"Estrategia: recall@5 empatado ({a}·{mejor[a]} contra {b}·{mejor[b]}: "
                               f"{abs(rec['diferencia_preguntas']):.1f} preguntas de diferencia); gana {ganadora} "
                               f"por MRR (+{abs(rr['diferencia']):.3f}; IC95 de {a} − {b}: "
                               f"[{rr['ic95'][0]:+.3f}, {rr['ic95'][1]:+.3f}]).")
            elif ta != tb:
                ganadora = a if ta < tb else b
                motivos.append(f"Estrategia: recall@5 y MRR empatados; gana {ganadora} por menos tokens de "
                               f"contexto ({min(ta, tb):.0f} contra {max(ta, tb):.0f}).")
            else:
                ganadora = "seccion"
                motivos.append("Estrategia: empate en todo; queda seccion (chunks sin mezclar secciones).")
    else:
        ganadora = estrategias[0]

    # 3. Modo: hybrid solo si no pierde recall@5 en ningún tipo y mejora recall@5 o MRR más allá del ruido.
    modo = "vector"
    if "hybrid" in MODOS:
        pierde = [t for t in tipos
                  if resumen["por_tipo"][f"{ganadora}|hybrid|5|{t}"]["recall"]
                  < resumen["por_tipo"][f"{ganadora}|vector|5|{t}"]["recall"]]
        mejora = [m for m in ("recall", "rr")
                  if (lambda c: c["diferencia"] > 0 and not bootstrap.es_ruido(c))(
                      bootstrap.diferencia_pareada(_por_pregunta(filas, ganadora, "hybrid", 5, m),
                                                   _por_pregunta(filas, ganadora, "vector", 5, m)))]
        if not pierde and mejora:
            modo = "hybrid"
            motivos.append(f"Modo: hybrid (no pierde en ningún tipo y mejora {', '.join(mejora)} más allá del ruido).")
        else:
            motivos.append("Modo: vector (hybrid " + (f"pierde recall@5 en {pierde}" if pierde
                                                       else "no mejora más allá del ruido") + ").")

    # 4. k
    r3, r5 = g[clave(ganadora, modo, 3)]["recall"], g[clave(ganadora, modo, 5)]["recall"]
    top_k = 3 if r3 == r5 else 5
    motivos.append(f"k: {top_k} (recall@3 {r3:.3f} · recall@5 {r5:.3f}).")

    # 5. Alertas por tipo
    alertas = []
    for t in ("parafrasis", "cruza_documentos"):
        if f"{ganadora}|{modo}|{top_k}|{t}" not in resumen["por_tipo"]:
            continue                      # Corrida con --limit sin ese tipo
        propio = resumen["por_tipo"][f"{ganadora}|{modo}|{top_k}|{t}"]["recall"]
        for clave_tipo, v in resumen["por_tipo"].items():
            s, m, k, tt = clave_tipo.split("|")
            if tt == t and int(k) == top_k and v["recall"] > propio:
                alertas.append(f"{t}: {s}·{m} tiene recall@{top_k} {v['recall']:.3f} contra {propio:.3f}.")
    return {"strategy": ganadora, "mode": modo, "top_k": top_k, "motivos": motivos, "alertas": alertas,
            "provisoria": resumen["sin_revision"] > 0}


def a_markdown(resumen: dict, carpeta: str) -> str:
    L = [f"# Evals de retrieval — corrida {carpeta}", ""]
    if resumen["sin_revision"]:
        L += [f"> **PROVISORIO:** {resumen['sin_revision']} de {resumen['preguntas']} preguntas sin revisión humana.", ""]
    L += [f"{resumen['preguntas']} preguntas con respuesta. Cobertura por evidencia textual (L5).", "",
          "## Global", "", "| Estrategia | Modo | k | Recall | Precision | Hit | MRR | Tokens de contexto | Latencia p50 / p95 (s) |",
          "|---|---|---|---|---|---|---|---|---|"]
    for clave, v in resumen["globales"].items():
        s, m, k = clave.split("|")
        lat = resumen["latencias"][f"{s}|{m}"]
        L.append(f"| {s} | {m} | {k} | {v['recall']:.3f} | {v['precision']:.3f} | {v['hit']:.3f} | {v['mrr']:.3f} "
                 f"| {v['tokens_contexto']:.0f} | {lat['p50']:.3f} / {lat['p95']:.3f} |")
    L += ["", "## Recall@5 y MRR@5 por tipo de pregunta", ""]
    tipos = sorted({c.split("|")[3] for c in resumen["por_tipo"]})
    configs = sorted({tuple(c.split("|")[:2]) for c in resumen["por_tipo"]})
    L += ["| Estrategia · modo | " + " | ".join(f"{t} (n={resumen['por_tipo'][f'{configs[0][0]}|{configs[0][1]}|5|{t}']['n']})"
                                               for t in tipos) + " |",
          "|---|" + "---|" * len(tipos)]
    for s, m in configs:
        celdas = [f"{resumen['por_tipo'][f'{s}|{m}|5|{t}']['recall']:.2f} · {resumen['por_tipo'][f'{s}|{m}|5|{t}']['mrr']:.2f}"
                  for t in tipos]
        L.append(f"| {s} · {m} | " + " | ".join(celdas) + " |")
    L += ["", f"## ¿Es ruido? Contra la línea base `{resumen['base'].replace('|', ' · ')}`", "",
          "Bootstrap pareado por pregunta (10.000 sorteos) y McNemar sobre hit. Diferencia en preguntas: con 30, 1 = 3,3 pts.", "",
          "| Configuración | Δ recall (preguntas) | IC 95 % Δ recall | Δ MRR | IC 95 % Δ MRR | hit: gana / pierde · p |",
          "|---|---|---|---|---|---|"]
    for clave, c in resumen["comparaciones"].items():
        r, rr, (ga, gb, p) = c["recall"], c["rr"], c["hit_mcnemar"]
        L.append(f"| {clave.replace('|', ' · ')} | {r['diferencia_preguntas']:+.1f} | [{r['ic95'][0]:+.3f}, {r['ic95'][1]:+.3f}] "
                 f"| {rr['diferencia']:+.3f} | [{rr['ic95'][0]:+.3f}, {rr['ic95'][1]:+.3f}] | {ga} / {gb} · {p:.3f} |")
    L += ["", "## Preguntas que fallan (L5: el promedio esconde dónde falla)", "",
          "| Estrategia · modo | recall@3 < 1 | recall@5 < 1 | chunk útil no primero (k=5) |", "|---|---|---|---|"]
    for clave, v in resumen["fallas"].items():
        L.append(f"| {clave.replace('|', ' · ')} | " + " | ".join(", ".join(v[c]) or "—" for c in
                                                             ("recall@3<1", "recall@5<1", "no_primero@5")) + " |")
    d = resumen["decision"]
    L += ["", "## Decisión según el criterio escrito antes de correr", "",
          f"**{d['strategy']} · {d['mode']} · k={d['top_k']}**" + (" (provisoria)" if d["provisoria"] else ""), ""]
    L += [f"- {m}" for m in d["motivos"]]
    if d["alertas"]:
        L += ["", "Alertas por tipo:"] + [f"- {a}" for a in d["alertas"]]
    return "\n".join(L) + "\n"


def escribir_resumen(carpeta: Path) -> dict:
    if carpeta.name.endswith("_generation"):
        golden = {p["id"]: p for p in label_chunks.cargar(label_chunks.DATASET)}
        resumen = generation.resumir(generation.leer_filas(carpeta), golden)
        markdown = generation.a_markdown(resumen, carpeta.name)
    else:
        filas = [json.loads(l) for l in (carpeta / "rows.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
        resumen = resumir(filas)
        markdown = a_markdown(resumen, carpeta.name)
    (carpeta / "summary.json").write_text(json.dumps(resumen, ensure_ascii=False, indent=2), encoding="utf-8")
    (carpeta / "summary.md").write_text(markdown, encoding="utf-8")
    return resumen


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Suite de evals de Nubbix Assist.")
    parser.add_argument("--stage", choices=["retrieval", "generation"], help="Etapa a correr.")
    parser.add_argument("--limit", type=int, help="Solo las primeras N preguntas (prueba rápida).")
    parser.add_argument("--summary", type=Path, help="Recalcula el resumen de una corrida guardada.")
    parser.add_argument("--resume", type=Path, help="Retoma una corrida de generación cortada.")
    parser.add_argument("--rejuzgar", type=Path, help="Vuelve a llamar solo a los jueces de una corrida de generación.")
    parser.add_argument("--juez", choices=generation.JUECES, help="Con --rejuzgar: solo este juez.")
    parser.add_argument("--ids", nargs="+", help="Con --rejuzgar: solo estas preguntas.")
    args = parser.parse_args()

    if args.summary:
        carpeta = args.summary
    elif args.rejuzgar:
        carpeta = args.rejuzgar
        generation.rejuzgar(carpeta, {p["id"]: p for p in cargar_golden(None)},
                            jueces=(args.juez,) if args.juez else generation.JUECES,
                            ids=set(args.ids) if args.ids else None)
    elif args.resume:
        carpeta = args.resume
        generation.correr(cargar_golden(args.limit), carpeta)
    elif args.stage:
        preguntas = cargar_golden(args.limit)
        carpeta = RESULTS_DIR / f"{datetime.now():%Y%m%d_%H%M%S}_{args.stage}"
        carpeta.mkdir(parents=True)
        if args.stage == "retrieval":
            correr_retrieval(preguntas, carpeta)
        else:
            generation.correr(preguntas, carpeta)
    else:
        parser.error("Indicar --stage, --resume, --rejuzgar o --summary.")
    carpeta = carpeta.resolve()
    escribir_resumen(carpeta)
    print((carpeta / "summary.md").read_text(encoding="utf-8"))
    log(f"Resultados en {carpeta.relative_to(config.PROJECT_ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
