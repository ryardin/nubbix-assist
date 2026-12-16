"""Etapa de generación de la suite (L5: groundedness, correctitud y abstención). La despacha evals/runner.py.

    python -m evals.runner --stage generation                    # corrida nueva
    python -m evals.runner --stage generation --limit 3          # prueba rápida
    python -m evals.runner --resume   evals/results/<carpeta>    # retoma una corrida cortada
    python -m evals.runner --rejuzgar evals/results/<carpeta>    # solo vuelve a llamar a los jueces
                                                                 # (opcional: --juez correctness --ids G-27)
    python -m evals.runner --summary  evals/results/<carpeta>    # recalcula sin llamar a nada

Diseño y criterio en docs/decisiones.md (fase 6, escrito antes de correr):
- {fijo, seccion} × vector × k=5 sobre las 36 preguntas; generador fijo (gemini), sin failover,
  para comparar las estrategias con el mismo modelo.
- Juez de faithfulness (chunks CITADOS + pregunta + respuesta) y juez de correctitud (pregunta + referencia
  + respuesta), con Anthropic Haiku: un proveedor distinto del generador.
- Cada fila se escribe apenas llega (caché de L5 y --resume del PI_1). Gana la última fila de
  cada estrategia × pregunta, así que retomar no duplica nada.
"""

import json
import shutil
import sys
import time
from pathlib import Path

from evals import bootstrap
from evals.generation_metrics import citas_pertinentes, diagnostico, hechos_clave
from evals.judges import correctitud, faithfulness, juzgar_correctness, juzgar_faithfulness
from evals.retrieval_metrics import metricas
from src import config, embeddings, metrics
from src.generator import citas_en_texto
from src.pipeline import PipelineError, ServicioNoDisponibleError, run

ESTRATEGIAS = ("fijo", "seccion")       # Las dos (decisión de la fase 6, con el OK del usuario)
MODO, K = "vector", 5
GENERADOR = "gemini"
JUECES = ("faithfulness", "correctness")
# Pausas del PI_1 (run_evals.py): cuota gratuita de Gemini flash-lite ~15 pedidos por minuto.
PAUSA_S = {"gemini": 4.5, "groq": 20.0, "anthropic": 0.5}
ESPERA_SIN_SERVICIO_S, REINTENTOS_SIN_SERVICIO = 60, 3


def log(mensaje: str) -> None:
    print(mensaje, file=sys.stderr, flush=True)


def _costo(calls: list[dict]) -> float | None:
    costos = [metrics.call_cost(c, metrics.load_pricing()) for c in calls if c]
    return None if None in costos else round(sum(costos), 8)


# --------------------------------------------------------------------------- #
# Una pregunta: generar y juzgar
# --------------------------------------------------------------------------- #
def generar(p: dict, strategy: str) -> dict:
    strategy_id = config.STRATEGIES[strategy]
    fila = {"id": p["id"], "tipo": p["tipo"], "fuera_de_base": p["fuera_de_base"], "strategy": strategy,
            "strategy_id": strategy_id, "mode": MODO, "top_k": K}
    for intento in range(1, REINTENTOS_SIN_SERVICIO + 2):
        try:
            r = run(p["pregunta"], strategy=strategy, mode=MODO, top_k=K, providers=[GENERADOR], usar_cache=True)
            break
        except ServicioNoDisponibleError as error:
            if intento > REINTENTOS_SIN_SERVICIO:
                return {**fila, "status": "servicio_no_disponible", "error": str(error), "calls": error.calls}
            log(f"   [{GENERADOR}] {p['id']}: sin respuesta, espero {ESPERA_SIN_SERVICIO_S} s "
                f"(reintento {intento}/{REINTENTOS_SIN_SERVICIO})")
            time.sleep(ESPERA_SIN_SERVICIO_S)
        except PipelineError as error:
            return {**fila, "status": type(error).__name__, "error": str(error), "calls": error.calls}

    ids = [c.id for c in r.retrieval.chunks]
    citados = citas_en_texto(r.output.system_answer)
    fila.update({
        "status": "ok", "provider": r.provider, "model": r.model, "answer": r.output.system_answer,
        "abstained": r.abstained, "ids_recuperados": ids, "citados": citados,
        "chunks_citados": [[c.chunk_id, c.content] for c in r.output.chunks_related],
        "validation_retries": r.validation_retries,
        "llamadas_citas_invalidas": sum(c["outcome"] == "invalid_citations" for c in r.calls),
        "llamadas_schema_invalido": sum(c["outcome"] == "invalid" for c in r.calls),
        "calls": r.calls, "gen_cost_usd": _costo(r.calls),
        "latency_s": {"retrieval": r.retrieval.latency_s, "generation": r.generation_latency_s, "total": r.latency_s},
    })
    if not p["fuera_de_base"]:
        fila["recall"] = metricas(ids, p["chunks_por_pieza"][strategy_id], p["piezas_partidas"][strategy_id], K)["recall"]
    return fila


def juzgar(fila: dict, p: dict, jueces: tuple[str, ...] = JUECES) -> dict:
    """Llama a los jueces que correspondan. Sin juez: fuera de base y abstenciones (decisión de la fase 6).

    `jueces`: cuáles llamar; el veredicto guardado de los demás se conserva.
    """
    juicios = {"faithfulness": None, "correctness": None, **(fila.get("juicios") or {})}
    juicios.update({j: None for j in jueces})
    if fila["status"] == "ok" and not fila["abstained"]:
        if "faithfulness" in jueces:
            juicios["faithfulness"] = juzgar_faithfulness([tuple(c) for c in fila["chunks_citados"]], p["pregunta"],
                                                           fila["answer"])
            time.sleep(PAUSA_S[config.JUDGE_PROVIDER])
        if "correctness" in jueces and not p["fuera_de_base"]:
            juicios["correctness"] = juzgar_correctness(p["pregunta"], p["respuesta_referencia"], fila["answer"])
    fila["juicios"] = juicios
    fila["judge_cost_usd"] = _costo([j["call"] for j in juicios.values() if j and j["call"]])
    return fila


def _escribir(f, fila: dict) -> None:
    f.write(json.dumps(fila, ensure_ascii=False) + "\n")
    f.flush()


def leer_filas(carpeta: Path) -> list[dict]:
    """Última fila de cada estrategia × pregunta (las anteriores son intentos fallidos o rejuzgados)."""
    filas = {}
    for linea in (carpeta / "rows.jsonl").read_text(encoding="utf-8").splitlines():
        if linea.strip():
            fila = json.loads(linea)
            filas[(fila["strategy"], fila["id"])] = fila
    return list(filas.values())


def correr(preguntas: list[dict], carpeta: Path) -> None:
    """Corrida nueva o retomada: saltea las filas que ya están ok."""
    hechas = set()
    if (carpeta / "rows.jsonl").exists():
        hechas = {(f["strategy"], f["id"]) for f in leer_filas(carpeta) if f["status"] == "ok"}
        log(f"Retomando: {len(hechas)} filas ok ya guardadas.")
    # Una sola request a Voyage para todas las preguntas (ya están en la caché desde la fase 5).
    embeddings.embeddear_con_cache([p["pregunta"] for p in preguntas], config.EMBEDDING["input_type_query"])
    with (carpeta / "rows.jsonl").open("a", encoding="utf-8", newline="\n") as f:
        for strategy in ESTRATEGIAS:
            for p in preguntas:
                if (strategy, p["id"]) in hechas:
                    continue
                fila = generar(p, strategy)
                time.sleep(PAUSA_S[GENERADOR])
                fila = juzgar(fila, p)
                _escribir(f, fila)
                log(f"{strategy} · {p['id']}: {fila['status']}" + (
                    f" · abst={fila['abstained']} · faith={faithfulness(fila['juicios']['faithfulness'])}"
                    f" · corr={correctitud(fila['juicios']['correctness'])}" if fila["status"] == "ok" else ""))


def rejuzgar(carpeta: Path, preguntas: dict[str, dict], jueces: tuple[str, ...] = JUECES,
             ids: set[str] | None = None) -> None:
    """Vuelve a llamar solo a los jueces sobre las respuestas guardadas (después de calibrar).

    `jueces` e `ids` limitan qué se rejuzga, por ejemplo si cambió la referencia de una pregunta.
    """
    if ids and (desconocidos := ids - set(preguntas)):
        raise SystemExit(f"Preguntas que no están en el golden: {', '.join(sorted(desconocidos))}")
    filas = leer_filas(carpeta)
    anterior = carpeta / f"rows_antes_de_rejuzgar_{time.strftime('%Y%m%d_%H%M%S')}.jsonl"
    shutil.copy(carpeta / "rows.jsonl", anterior)
    log(f"Copia de los veredictos anteriores: {anterior.name}")
    with (carpeta / "rows.jsonl").open("w", encoding="utf-8", newline="\n") as f:
        for fila in filas:
            if fila["status"] == "ok" and (ids is None or fila["id"] in ids):
                fila = juzgar(fila, preguntas[fila["id"]], jueces)
                log(f"rejuzgada {fila['strategy']} · {fila['id']}")
            _escribir(f, fila)


# --------------------------------------------------------------------------- #
# Resumen (desde rows.jsonl, sin llamar a ningún modelo)
# --------------------------------------------------------------------------- #
def _percentil(valores: list[float], q: float) -> float | None:
    if not valores:
        return None
    ordenados = sorted(valores)
    return ordenados[min(len(ordenados) - 1, int(q * len(ordenados)))]


def _media(valores: list) -> float | None:
    valores = [v for v in valores if v is not None]
    return sum(valores) / len(valores) if valores else None


def puntuar(fila: dict, p: dict) -> dict:
    """Métricas de una fila. Se recalculan siempre desde la caché: cambiar una fórmula no llama a nadie."""
    if fila["status"] != "ok":
        return {"error": True}
    j = fila.get("juicios") or {}
    if p["fuera_de_base"]:
        return {"abstencion_correcta": fila["abstained"], "faithfulness": faithfulness(j.get("faithfulness"))}
    presentes, total = hechos_clave(fila["answer"], p["hechos_clave"])
    f = faithfulness(j.get("faithfulness"))
    c = 0.0 if fila["abstained"] else correctitud(j.get("correctness"))
    ilegibles = [n for n, v in j.items() if v and v.get("error")]
    return {
        "recall": fila["recall"], "faithfulness": f, "correctitud": c,
        "hechos": (presentes, total), "abstencion_indebida": fila["abstained"],
        "citas_pertinentes": citas_pertinentes(fila["citados"], p["chunks_esperados"][fila["strategy_id"]]),
        # Un veredicto ilegible no es "fiel": sin dato, la pregunta queda sin diagnóstico (L5).
        "diagnostico": "sin_veredicto" if ilegibles else diagnostico(fila["recall"], f, c),
        "juez_ilegible": ilegibles,
    }


def resumir(filas: list[dict], golden: dict[str, dict]) -> dict:
    por_estrategia, detalle = {}, {}
    for strategy in sorted({f["strategy"] for f in filas}):
        sub = [f for f in filas if f["strategy"] == strategy]
        pts = {f["id"]: puntuar(f, golden[f["id"]]) for f in sub}
        detalle[strategy] = pts
        ok = [f for f in sub if f["status"] == "ok"]
        con = {i: m for i, m in pts.items() if not golden[i]["fuera_de_base"] and not m.get("error")}
        fuera = {i: m for i, m in pts.items() if golden[i]["fuera_de_base"] and not m.get("error")}
        hechos = [m["hechos"] for m in con.values()]
        diag = {}
        for i, m in sorted(con.items()):
            diag.setdefault(m["diagnostico"], []).append(i)
        lat = {etapa: [f["latency_s"][etapa] for f in ok] for etapa in ("retrieval", "generation", "total")}
        por_tipo = {}
        for tipo in sorted({golden[i]["tipo"] for i in con}):
            mt = [m for i, m in con.items() if golden[i]["tipo"] == tipo]
            por_tipo[tipo] = {"n": len(mt), "correctitud": _media([m["correctitud"] for m in mt]),
                              "faithfulness": _media([m["faithfulness"] for m in mt])}
        por_estrategia[strategy] = {
            "filas": len(sub), "errores": [f["id"] for f in sub if f["status"] != "ok"],
            "con_respuesta": len(con),
            "faithfulness": _media([m["faithfulness"] for m in con.values()]),
            "faithfulness_n": sum(m["faithfulness"] is not None for m in con.values()),
            "faithfulness_lt1": sorted(i for i, m in con.items() if m["faithfulness"] is not None and m["faithfulness"] < 1),
            "correctitud": _media([m["correctitud"] for m in con.values()]),
            "correctas": sum(m["correctitud"] == 1 for m in con.values()),
            "parciales": sorted(i for i, m in con.items() if m["correctitud"] == 0.5),
            "incorrectas": sorted(i for i, m in con.items() if m["correctitud"] == 0),
            "hechos_clave": sum(h[0] for h in hechos) / max(1, sum(h[1] for h in hechos)),
            "hechos_faltan": sorted(i for i, m in con.items() if m["hechos"][0] < m["hechos"][1]),
            "citas_pertinentes": _media([m["citas_pertinentes"] for m in con.values()]),
            "abstencion_correcta": (sum(m["abstencion_correcta"] for m in fuera.values()), len(fuera)),
            "no_se_abstuvo": sorted(i for i, m in fuera.items() if not m["abstencion_correcta"]),
            "abstencion_indebida": sorted(i for i, m in con.items() if m["abstencion_indebida"]),
            "juez_ilegible": sorted(f"{i}:{n}" for i, m in pts.items() if not m.get("error") for n in m.get("juez_ilegible", [])),
            "validation_retries": sum(f["validation_retries"] for f in ok),
            "llamadas_citas_invalidas": sum(f["llamadas_citas_invalidas"] for f in ok),
            "llamadas_schema_invalido": sum(f["llamadas_schema_invalido"] for f in ok),
            "latencias": {e: {"p50": _percentil(v, 0.5), "p95": _percentil(v, 0.95)} for e, v in lat.items()},
            "gen_cost_usd_por_consulta": _media([f["gen_cost_usd"] for f in ok]),
            "judge_cost_usd_total": sum(f.get("judge_cost_usd") or 0 for f in ok),
            "gen_cost_usd_total": sum(f["gen_cost_usd"] or 0 for f in ok),
            "modelos": sorted({f"{f['provider']}:{f['model']}" for f in ok}),
            "diagnostico": diag, "por_tipo": por_tipo,
        }

    comparacion = None
    if {"fijo", "seccion"} <= set(detalle):
        comparacion = {}
        for metrica in ("correctitud", "faithfulness"):
            a, b = detalle["fijo"], detalle["seccion"]
            ids = [i for i in a if i in b and not golden[i]["fuera_de_base"] and not a[i].get("error")
                   and not b[i].get("error") and a[i][metrica] is not None and b[i][metrica] is not None]
            if ids:
                c = bootstrap.diferencia_pareada({i: a[i][metrica] for i in ids}, {i: b[i][metrica] for i in ids})
                comparacion[metrica] = {**c, "n": len(ids), "ruido": bootstrap.es_ruido(c)}
    return {"por_estrategia": por_estrategia, "comparacion": comparacion,
            "detalle": {s: {i: {k: v for k, v in m.items()} for i, m in d.items()} for s, d in detalle.items()},
            "hipotesis": hipotesis(por_estrategia, detalle)}


def hipotesis(pe: dict, detalle: dict) -> list[str]:
    """Las hipótesis H1 a H5 de docs/decisiones.md (fase 6), contra los números."""
    out = []
    s = pe.get("seccion")
    if s:
        f = s["faithfulness"]
        out.append(f"H1 (faithfulness ≥ 0,90 en seccion): {f:.3f} → " + ("se cumple" if f is not None and f >= 0.9 else "NO se cumple")
                   if f is not None else "H1: sin veredictos")
        ac, n = s["abstencion_correcta"]
        ind = len(s["abstencion_indebida"])
        out.append(f"H2 (abstención correcta 6/6 e indebida ≤ 1/30): {ac}/{n} y {ind}/{s['con_respuesta']} → "
                   + ("se cumple" if ac == n and ind <= 1 else "NO se cumple"))
        out.append(f"H4 (hechos clave ≥ 90 % en seccion): {s['hechos_clave']:.1%} → "
                   + ("se cumple" if s["hechos_clave"] >= 0.9 else "NO se cumple"))
    for h, pid, texto in (("H3", "G-22", "fijo responde peor G-22 y la falla es de retrieval"),
                          ("H5", "G-28", "G-28 es falla de generación")):
        celdas = []
        for st, d in sorted(detalle.items()):
            m = d.get(pid)
            if m and not m.get("error"):
                celdas.append(f"{st}: recall {m['recall']:.2f}, corr {m['correctitud']}, "
                              f"faith {m['faithfulness'] if m['faithfulness'] is None else round(m['faithfulness'], 2)}, "
                              f"{m['diagnostico']}")
        out.append(f"{h} ({texto}): " + ("; ".join(celdas) or "sin datos"))
    return out


def _fmt(v, d=3) -> str:
    return "—" if v is None else f"{v:.{d}f}"


def a_markdown(resumen: dict, carpeta: str) -> str:
    pe = resumen["por_estrategia"]
    est = sorted(pe)
    L = [f"# Evals de generación — corrida {carpeta}", "",
         f"vector · k={K} · generador fijo `{GENERADOR}` · jueces `{config.JUDGE_PROVIDER}` (L5). "
         "Faithfulness contra los chunks CITADOS; correctitud contra la referencia del golden.", "",
         "## Global", "", "| Métrica | " + " | ".join(est) + " |", "|---|" + "---|" * len(est)]

    def fila(nombre, fn):
        L.append(f"| {nombre} | " + " | ".join(fn(pe[s]) for s in est) + " |")

    fila("Filas (errores)", lambda s: f"{s['filas']} ({len(s['errores'])})")
    fila("Faithfulness (n con veredicto)", lambda s: f"{_fmt(s['faithfulness'])} ({s['faithfulness_n']})")
    fila("Correctitud (1 / 0,5 / 0)", lambda s: f"{_fmt(s['correctitud'])} ({s['correctas']} / {len(s['parciales'])} / {len(s['incorrectas'])})")
    fila("Hechos clave presentes", lambda s: f"{s['hechos_clave']:.1%}")
    fila("Citas pertinentes", lambda s: _fmt(s["citas_pertinentes"]))
    fila("Abstención correcta (fuera de base)", lambda s: "{}/{}".format(*s["abstencion_correcta"]))
    fila("Abstención indebida (con respuesta)", lambda s: f"{len(s['abstencion_indebida'])}/{s['con_respuesta']}")
    fila("Reintentos de validación (citas · schema)", lambda s: f"{s['validation_retries']} ({s['llamadas_citas_invalidas']} · {s['llamadas_schema_invalido']})")
    fila("Veredictos ilegibles", lambda s: str(len(s["juez_ilegible"])))
    for etapa in ("retrieval", "generation", "total"):
        fila(f"Latencia {etapa} p50 / p95 (s)", lambda s, e=etapa: f"{_fmt(s['latencias'][e]['p50'], 2)} / {_fmt(s['latencias'][e]['p95'], 2)}")
    fila("USD por consulta (generación)", lambda s: _fmt(s["gen_cost_usd_por_consulta"], 6))
    fila("USD de la corrida (generación · jueces)", lambda s: f"{s['gen_cost_usd_total']:.4f} · {s['judge_cost_usd_total']:.4f}")
    fila("Modelos", lambda s: ", ".join(s["modelos"]))

    tipos = sorted({t for s in est for t in pe[s]["por_tipo"]})
    L += ["", "## Correctitud · faithfulness por tipo", "", "| Estrategia | " + " | ".join(
        f"{t} (n={pe[est[0]]['por_tipo'].get(t, {}).get('n', '?')})" for t in tipos) + " |", "|---|" + "---|" * len(tipos)]
    for s in est:
        L.append(f"| {s} | " + " | ".join(
            f"{_fmt(pe[s]['por_tipo'][t]['correctitud'], 2)} · {_fmt(pe[s]['por_tipo'][t]['faithfulness'], 2)}"
            if t in pe[s]["por_tipo"] else "—" for t in tipos) + " |")

    L += ["", "## Diagnóstico (L5 › ¿falló el retrieval o la generación?)", "",
          "| Estrategia | funciona | retrieval | generación (agrega datos) | generación o etiqueta | sin veredicto |",
          "|---|---|---|---|---|---|"]
    for s in est:
        d = pe[s]["diagnostico"]
        L.append(f"| {s} | {len(d.get('funciona', []))} | " + " | ".join(
            ", ".join(d.get(c, [])) or "—" for c in ("retrieval", "generacion_agrega", "generacion_o_etiqueta", "sin_veredicto")) + " |")

    L += ["", "## Dónde falla cada una", "", "| Estrategia | faithfulness < 1 | parciales | incorrectas | faltan hechos clave | no se abstuvo (fuera de base) | abstención indebida | veredicto ilegible | error |",
          "|---|---|---|---|---|---|---|---|---|"]
    for s in est:
        v = pe[s]
        L.append(f"| {s} | " + " | ".join(", ".join(x) or "—" for x in (
            v["faithfulness_lt1"], v["parciales"], v["incorrectas"], v["hechos_faltan"], v["no_se_abstuvo"],
            v["abstencion_indebida"], v["juez_ilegible"], v["errores"])) + " |")

    if resumen["comparacion"]:
        L += ["", "## fijo − seccion: ¿es ruido? (bootstrap pareado, criterio de la fase 5)", "",
              "| Métrica | n | Δ (preguntas) | IC 95 % | mejoran / empeoran | ¿ruido? |", "|---|---|---|---|---|---|"]
        for m, c in resumen["comparacion"].items():
            L.append(f"| {m} | {c['n']} | {c['diferencia_preguntas']:+.1f} | [{c['ic95'][0]:+.3f}, {c['ic95'][1]:+.3f}] "
                     f"| {c['mejoran']} / {c['empeoran']} | {'sí' if c['ruido'] else 'no'} |")
    L += ["", "## Hipótesis (escritas antes de correr)", ""] + [f"- {h}" for h in resumen["hipotesis"]]
    return "\n".join(L) + "\n"
