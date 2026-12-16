"""Ingesta: corpus → chunks → embeddings → Chroma, con un comando por estrategia.

Ingesta y consulta son procesos separados (consigna): el índice se construye acá una vez y
src/ solo lo lee; nunca se re-embeddea al consultar.

Uso:
    python -m ingest.ingest --strategy seccion
    python -m ingest.ingest --strategy fijo                  # 100/25 (config)
    python -m ingest.ingest --strategy all
    python -m ingest.ingest --strategy fijo --tamanio 150 --overlap 30

Solo se indexan documentos aprobados (ingest/aprobacion.py): si uno cambió, frena con código 65 y
queda el índice anterior. Si hay secciones en cuarentena, indexa el resto y termina con 3.

Cada corrida borra y recrea la colección de esa configuración (corre de cero). El resumen va
por stdout en JSON; los logs, por stderr.
"""

import argparse
import json
import logging
import sys
import time

from ingest import aprobacion, chunking
from ingest.loader import cargar_corpus
from src import config, embeddings, metrics, vector_store

logger = logging.getLogger("ingest")

EXIT_CUARENTENA = 3       # Se indexó, pero faltan secciones
EXIT_NO_APROBADO = 65     # EX_DATAERR: no se indexó nada


def ingestar(estrategia: str, *, tamanio: int, overlap: int, max_tokens: int) -> dict:
    """Construye el índice de una estrategia y devuelve un resumen (sin texto del corpus)."""
    inicio = time.perf_counter()
    params = {"tamanio": tamanio, "overlap": overlap, "max_tokens": max_tokens}
    strategy_id = chunking.strategy_id(estrategia, **params)

    docs, cuarentena = aprobacion.verificar(cargar_corpus())
    chunks = chunking.chunkear(docs, estrategia, **params)
    ids = [c.id for c in chunks]
    if len(set(ids)) != len(ids):
        raise RuntimeError(f"IDs repetidos en {strategy_id}: los IDs tienen que ser únicos y deterministas.")
    logger.info("%s: %d documentos → %d chunks", strategy_id, len(docs), len(chunks))

    resultado = embeddings.embeddear([c.texto for c in chunks], config.EMBEDDING["input_type_document"])

    coleccion = vector_store.recrear(strategy_id)
    vector_store.escribir(coleccion, ids, resultado.vectores, [c.texto for c in chunks], [c.metadatos for c in chunks])
    guardados = coleccion.count()
    if guardados != len(chunks):
        raise RuntimeError(f"Se escribieron {len(chunks)} chunks y la colección tiene {guardados}.")

    costo = metrics.call_cost(
        {"model": resultado.model, "prompt_tokens": resultado.tokens, "completion_tokens": 0},
        metrics.load_pricing(),
    )
    return {
        **vector_store.info(coleccion),
        "documentos": {d.source: d.hash for d in docs},
        "cuarentena": cuarentena,
        "tokens_embeddings": resultado.tokens,
        "costo_usd_lista": costo,
        "latencia_embeddings_s": resultado.latency_s,
        "latencia_total_s": round(time.perf_counter() - inicio, 3),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Construye el índice de Chroma desde data/corpus/.")
    parser.add_argument("--strategy", required=True, choices=[*chunking.ESTRATEGIAS, "all"])
    parser.add_argument("--tamanio", type=int, default=config.FIJO_TOKENS, help="fijo: tokens por ventana")
    parser.add_argument("--overlap", type=int, default=config.FIJO_OVERLAP, help="fijo: tokens de overlap")
    parser.add_argument("--max-tokens", type=int, default=config.SECCION_MAX_TOKENS, help="seccion: tope por chunk")
    parser.add_argument("-v", "--verbose", action="store_true", help="Logs por stderr")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING, stream=sys.stderr,
                        format="%(levelname)s %(name)s: %(message)s")

    estrategias = chunking.ESTRATEGIAS if args.strategy == "all" else (args.strategy,)
    try:
        resumenes = [
            ingestar(e, tamanio=args.tamanio, overlap=args.overlap, max_tokens=args.max_tokens)
            for e in estrategias
        ]
    except config.ConfigError as error:
        print(f"Error de configuración: {error}", file=sys.stderr)
        return 78
    except aprobacion.NoAprobadoError as error:
        print(f"Ingesta frenada: {error}", file=sys.stderr)
        return EXIT_NO_APROBADO
    print(json.dumps(resumenes, ensure_ascii=False, indent=2))
    if any(r["cuarentena"] for r in resumenes):
        print("Aviso: hay secciones en cuarentena, que no se indexaron (ver 'cuarentena').", file=sys.stderr)
        return EXIT_CUARENTENA
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    sys.exit(main())
