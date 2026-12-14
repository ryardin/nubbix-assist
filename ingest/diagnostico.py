"""Diagnóstico de chunking, SIN embeddings (L2, "Cómo se decide entre estrategias").

Antes de gastar en evals: leer los chunks a ojo y contar cuántas unidades de información
quedaron partidas. "Una regla partida no la puede recuperar entera ningún modelo."

En este corpus cada regla o ítem de lista ocupa una línea. Una regla está PARTIDA en una
estrategia si ningún chunk la contiene completa.

Uso:
    python -m ingest.diagnostico                      # resumen de las dos estrategias
    python -m ingest.diagnostico --mostrar fijo       # además, imprime cada chunk de `fijo`
    python -m ingest.diagnostico --tamanio 150 --overlap 30
"""

import argparse
import statistics
import sys

from ingest import chunking
from ingest.loader import Documento, cargar_corpus
from src import config, embeddings


def reglas(docs: list[Documento]) -> list[tuple[str, str, str]]:
    """(source, sección, línea) de cada regla o ítem del corpus."""
    return [
        (doc.source, s.titulo, linea.strip())
        for doc in docs
        for s in doc.secciones
        for linea in s.cuerpo.splitlines()
        if linea.strip()
    ]


def diagnosticar(nombre: str, chunks: list[chunking.Chunk], todas: list[tuple[str, str, str]]) -> dict:
    por_doc: dict[str, list[str]] = {}
    for c in chunks:
        por_doc.setdefault(c.metadatos["source"], []).append(c.texto)
    partidas = [r for r in todas if not any(r[2] in texto for texto in por_doc.get(r[0], []))]
    tokens = [c.metadatos["n_tokens"] for c in chunks]
    multi = sum(1 for c in chunks if len(c.metadatos["sections"]) > 1)
    return {
        "nombre": nombre,
        "chunks": len(chunks),
        "tokens_min": min(tokens),
        "tokens_mediana": statistics.median(tokens),
        "tokens_max": max(tokens),
        "tokens_total": sum(tokens),
        "multi_seccion": multi,
        "partidas": partidas,
    }


def imprimir_chunks(chunks: list[chunking.Chunk]) -> None:
    for c in chunks:
        m = c.metadatos
        print(f"\n─── {c.id} · {m['n_tokens']} tokens · secciones: {' | '.join(m['sections'])}")
        print(c.texto)


def main() -> int:
    parser = argparse.ArgumentParser(description="Diagnóstico de chunking sin embeddings (L2).")
    parser.add_argument("--tamanio", type=int, default=config.FIJO_TOKENS)
    parser.add_argument("--overlap", type=int, default=config.FIJO_OVERLAP)
    parser.add_argument("--max-tokens", type=int, default=config.SECCION_MAX_TOKENS)
    parser.add_argument("--mostrar", choices=chunking.ESTRATEGIAS, help="Imprime los chunks de esa estrategia")
    args = parser.parse_args()
    params = {"tamanio": args.tamanio, "overlap": args.overlap, "max_tokens": args.max_tokens}

    docs = cargar_corpus()
    todas = reglas(docs)
    tokens_corpus = sum(embeddings.contar_tokens(d.texto) for d in docs)
    print(f"Corpus: {len(docs)} documentos · {sum(len(d.secciones) for d in docs)} secciones · "
          f"{len(todas)} reglas (líneas) · {tokens_corpus} tokens ({config.EMBEDDING['model']})")

    resultados = []
    for estrategia in chunking.ESTRATEGIAS:
        chunks = chunking.chunkear(docs, estrategia, **params)
        resultados.append(diagnosticar(chunking.strategy_id(estrategia, **params), chunks, todas))
        if args.mostrar == estrategia:
            imprimir_chunks(chunks)

    print(f"\n{'Estrategia':<14} {'chunks':>6} {'tokens mín/med/máx':>20} {'tokens total':>13} "
          f"{'tocan >1 sección':>17} {'reglas partidas':>16}")
    for r in resultados:
        print(f"{r['nombre']:<14} {r['chunks']:>6} "
              f"{r['tokens_min']:>8}/{r['tokens_mediana']:>5}/{r['tokens_max']:<5} {r['tokens_total']:>13} "
              f"{r['multi_seccion']:>9} de {r['chunks']:<4} {len(r['partidas']):>8} de {len(todas)}")

    for r in resultados:
        if r["partidas"]:
            print(f"\nReglas partidas en {r['nombre']}:")
            for source, seccion, linea in r["partidas"]:
                print(f"  - [{source} › {seccion}] ({embeddings.contar_tokens(linea)} tokens) {linea[:90]}")
    return 0


if __name__ == "__main__":
    # La consola de Windows usa cp1252: se fuerza UTF-8 para imprimir tildes y símbolos.
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    sys.exit(main())
