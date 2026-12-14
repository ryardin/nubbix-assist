"""Deriva los chunks esperados del golden dataset a partir de la evidencia, y verifica el dataset.

    python -m evals.label_chunks            # verifica; sale con 1 si algo no cierra
    python -m evals.label_chunks --write    # además escribe los chunks derivados en el dataset

Etiquetado por evidencia, no por ID (L2, L5; guía: "la misma fórmula en ambas estrategias"):
- `evidencia` es una lista de PIEZAS, y cada pieza, una lista de ALTERNATIVAS (texto copiado del
  documento). La pregunta necesita todas las piezas; cada pieza se cumple con cualquiera de sus
  alternativas.
- Un chunk cubre una pieza si contiene ENTERA alguna de sus alternativas (texto normalizado).
- Si ningún chunk la contiene entera, la pieza quedó PARTIDA por el chunking (pasa en `fijo`): se
  etiquetan los chunks que se superponen con ella y se reporta como dato de la comparación, no
  como error del dataset.

Por estrategia se guardan:
- `chunks_esperados[strategy_id]`: la unión de los chunks de todas las piezas (lo que pide la consigna);
- `chunks_por_pieza[strategy_id]`: los chunks de cada pieza, en orden (para el recall por pieza, fase 5);
- `piezas_partidas[strategy_id]`: los índices de las piezas que no entran enteras en ningún chunk.

Lee los chunks del índice real (Chroma), no los recalcula: la evidencia tiene que existir en el
índice que se consulta (L5). No llama a ninguna API.
"""

import argparse
import json
import sys
import unicodedata
from pathlib import Path

from ingest.loader import cargar_corpus
from src import config, vector_store

DATASET = config.PROJECT_ROOT / "evals" / "dataset.jsonl"
TIPOS = {"simple", "parafrasis", "termino_exacto", "cruza_documentos", "hard_negative", "fuera_de_base"}
CAMPOS = ["id", "tipo", "pregunta", "evidencia", "respuesta_referencia", "hechos_clave", "hard_negative",
          "fuera_de_base", "revision", "chunks_esperados"]
REVISIONES = {"pendiente", "ok"}


def normalizar(texto: str) -> str:
    """NFC y espacios colapsados: la comparación no depende de saltos de línea ni de dobles espacios."""
    return " ".join(unicodedata.normalize("NFC", texto).split())


def cargar(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(linea) for linea in f if linea.strip()]


def validar_forma(preguntas: list[dict], docs_norm: dict[str, str]) -> list[str]:
    """Errores de forma del dataset: campos, tipos, ids, evidencia que no existe, hechos sin respaldo."""
    errores = []
    ids = [p.get("id") for p in preguntas]
    for duplicado in {i for i in ids if ids.count(i) > 1}:
        errores.append(f"id repetido: {duplicado}")
    for p in preguntas:
        pid = p.get("id", "?")
        faltan = [c for c in CAMPOS if c not in p]
        if faltan:
            errores.append(f"{pid}: faltan campos {faltan}")
            continue
        if p["tipo"] not in TIPOS:
            errores.append(f"{pid}: tipo desconocido '{p['tipo']}'")
        if p["revision"] not in REVISIONES:
            errores.append(f"{pid}: revision tiene que ser {sorted(REVISIONES)}")
        if p["fuera_de_base"] != (p["tipo"] == "fuera_de_base"):
            errores.append(f"{pid}: fuera_de_base no coincide con el tipo")
        if p["fuera_de_base"]:
            if p["evidencia"] or p["hechos_clave"] or p["respuesta_referencia"]:
                errores.append(f"{pid}: una pregunta fuera de base no lleva evidencia, hechos ni referencia")
            continue
        if not p["evidencia"] or any(not pieza for pieza in p["evidencia"]):
            errores.append(f"{pid}: evidencia vacía o con una pieza sin alternativas")
            continue
        alternativas = [normalizar(a) for pieza in p["evidencia"] for a in pieza]
        for alt in alternativas:
            if not any(alt in texto for texto in docs_norm.values()):
                errores.append(f"{pid}: la evidencia no está en el corpus: «{alt[:70]}»")
        # Cada hecho clave tiene que estar en la evidencia: si no, el chequeo determinista mediría
        # un dato que el retrieval no puede traer.
        for hecho in p["hechos_clave"]:
            if not any(normalizar(hecho).lower() in alt.lower() for alt in alternativas):
                errores.append(f"{pid}: el hecho clave «{hecho}» no está en la evidencia")
    return errores


def ubicar(alternativa: str, docs: dict[str, str]) -> tuple[str, int, int] | None:
    """(source, inicio, fin) de la alternativa en el texto original del documento, si aparece tal cual."""
    for source, texto in docs.items():
        inicio = texto.find(alternativa)
        if inicio >= 0:
            return source, inicio, inicio + len(alternativa)
    return None


def etiquetar(pregunta: dict, chunks: list[vector_store.Resultado], docs: dict[str, str]) -> tuple[list[list[str]], list[int]]:
    """Chunks de cada pieza y los índices de las piezas partidas, para una estrategia."""
    chunks_norm = [(c, normalizar(c.texto)) for c in chunks]
    por_pieza, partidas = [], []
    for indice, pieza in enumerate(pregunta["evidencia"]):
        enteros = sorted({c.id for alt in pieza for c, texto in chunks_norm if normalizar(alt) in texto})
        if enteros:
            por_pieza.append(enteros)
            continue
        # Partida: los chunks que se superponen con alguna alternativa (offsets de `fijo`).
        superpuestos = set()
        for alt in pieza:
            lugar = ubicar(alt, docs)
            if lugar is None:
                continue
            source, inicio, fin = lugar
            for c in chunks:
                m = c.metadatos
                if m["source"] == source and "char_start" in m and m["char_start"] < fin and inicio < m["char_end"]:
                    superpuestos.add(c.id)
        por_pieza.append(sorted(superpuestos))
        partidas.append(indice)
    return por_pieza, partidas


def derivar(preguntas: list[dict], docs: dict[str, str]) -> tuple[list[str], dict]:
    """Deriva las etiquetas de cada pregunta (las actualiza en el lugar) desde el índice actual.

    Devuelve (ids cuyas etiquetas guardadas no coincidían, reporte por strategy_id).
    """
    distintos, reporte = [], {}
    chunks_por_estrategia = {sid: vector_store.todos(vector_store.abrir(sid)) for sid in config.STRATEGIES.values()}
    for p in preguntas:
        derivado = {"chunks_esperados": {}, "chunks_por_pieza": {}, "piezas_partidas": {}}
        for sid, chunks in chunks_por_estrategia.items():
            por_pieza, partidas = ([], []) if p["fuera_de_base"] else etiquetar(p, chunks, docs)
            derivado["chunks_esperados"][sid] = sorted({i for ids in por_pieza for i in ids})
            derivado["chunks_por_pieza"][sid] = por_pieza
            derivado["piezas_partidas"][sid] = partidas
            r = reporte.setdefault(sid, {"piezas": 0, "partidas": [], "sin_chunk": []})
            r["piezas"] += len(por_pieza)
            r["partidas"] += [f"{p['id']}#{i}" for i in partidas]
            r["sin_chunk"] += [f"{p['id']}#{i}" for i, ids in enumerate(por_pieza) if not ids]
        if any(p.get(k) != v for k, v in derivado.items()):
            distintos.append(p["id"])
        p.update(derivado)

    return distintos, reporte


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--write", action="store_true", help="Escribe los chunks derivados en el dataset.")
    parser.add_argument("--dataset", type=Path, default=DATASET)
    args = parser.parse_args()

    preguntas = cargar(args.dataset)
    docs = {d.source: d.texto for d in cargar_corpus()}
    errores = validar_forma(preguntas, {s: normalizar(t) for s, t in docs.items()})
    if errores:
        print("Errores en el dataset:", *errores, sep="\n  - ")
        return 1

    distintos, reporte = derivar(preguntas, docs)

    print(f"Dataset: {len(preguntas)} preguntas · "
          + " · ".join(f"{t} {sum(p['tipo'] == t for p in preguntas)}" for t in sorted(TIPOS)))
    pendientes = [p["id"] for p in preguntas if p["revision"] != "ok"]
    print(f"Revisión humana pendiente: {len(pendientes)} de {len(preguntas)}")
    for sid, r in reporte.items():
        print(f"{sid:12} piezas {r['piezas']:3} · partidas {len(r['partidas'])} {r['partidas'] or ''}"
              f" · sin ningún chunk {len(r['sin_chunk'])}")
    if any(r["sin_chunk"] for r in reporte.values()):
        print("ERROR: hay piezas sin ningún chunk: el índice no es el del corpus actual (reconstruir con ingest).")
        return 1

    if args.write:
        with args.dataset.open("w", encoding="utf-8", newline="\n") as f:
            for p in preguntas:
                f.write(json.dumps(p, ensure_ascii=False) + "\n")
        print(f"Escrito: {args.dataset.relative_to(config.PROJECT_ROOT)} ({len(distintos)} preguntas actualizadas)")
    elif distintos:
        print(f"Los chunks guardados no coinciden con los derivados en {len(distintos)} preguntas: "
              f"{distintos[:8]}{'…' if len(distintos) > 8 else ''}. Correr con --write.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
