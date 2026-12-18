"""CLI de Nubbix Assist: una pregunta → JSON {user_question, system_answer, chunks_related}.

Uso (desde la raíz del proyecto, con el venv activo y el índice construido):
    python -m src.main "¿Hasta qué día puedo cargar una rendición de gastos?"
    python -m src.main "..." --strategy fijo --top-k 3
    python -m src.main "..." --provider groq        (un solo proveedor, sin failover)
    type pregunta.txt | python -m src.main           (Windows: la pregunta por entrada estándar)
    python -m src.main "..." -v                      (más detalle en stderr)

Salida:
    stdout: SOLO el JSON del contrato, para que otro sistema lo consuma sin transformaciones
            (guía: "que el JSON de salida sea consumible por otro sistema").
    stderr: avisos y errores (reintentos, failover, el motivo de un error).

Códigos de salida (sysexits, reutilizado del PI_1):
    0   OK: el JSON está en stdout.
    65  ConsultaInvalidaError: pregunta vacía o demasiado larga.
    69  ServicioNoDisponibleError: ningún proveedor (o el de embeddings) respondió.
    76  ContratoInvalidoError: hubo respuesta, pero ninguna cumplió el contrato o las citas.
    78  ConfigError o CredencialesInvalidasError: falta una key, keys rechazadas, índice
        inexistente o construido con otro modelo, .env mal armado.
    2   Uso incorrecto de la CLI (argparse).
    1   Error inesperado (un bug).

Cada ejecución escribe una línea en data/metrics.jsonl (también si falla), con un request_id
que aparece además en cada línea de stderr, para cruzar las dos fuentes.
"""

import argparse
import logging
import sys
import time
import uuid

EXIT_CONFIG = 78          # EX_CONFIG

# config.py valida el entorno AL IMPORTARSE: ese error ocurre antes de main(), así que se
# atrapa acá para mostrar un mensaje claro en lugar de un traceback (PI_1).
try:
    from src import config, metrics
    from src.guard_setup import build_guardrails
    from src.pipeline import (
        ConsultaInvalidaError,
        ContratoInvalidoError,
        CredencialesInvalidasError,
        PipelineError,
        ServicioNoDisponibleError,
        run,
    )
    from src.prompts import DEFAULT_VERSION
    from src.retriever import MODES
except Exception as import_error:
    if type(import_error).__name__ != "ConfigError":
        raise
    print(f"error: configuración: {import_error}", file=sys.stderr)
    sys.exit(EXIT_CONFIG)

EXIT_OK = 0
EXIT_UNEXPECTED = 1
EXIT_INVALID_INPUT = 65   # EX_DATAERR
EXIT_UNAVAILABLE = 69     # EX_UNAVAILABLE
EXIT_BAD_CONTRACT = 76    # EX_PROTOCOL

logger = logging.getLogger("src.main")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m src.main",
        description="Responde una pregunta sobre la documentación interna de Nubbix, citando los "
                    "chunks usados. Imprime el JSON {user_question, system_answer, chunks_related}.",
    )
    parser.add_argument("question", nargs="?", help="La pregunta. Si se omite, se lee de la entrada estándar.")
    parser.add_argument("--strategy", choices=list(config.STRATEGIES), default=config.DEFAULT_STRATEGY,
                        help=f"Índice a consultar (por defecto {config.DEFAULT_STRATEGY}).")
    parser.add_argument("--mode", choices=list(MODES), default=config.DEFAULT_MODE,
                        help=f"Tipo de búsqueda (por defecto {config.DEFAULT_MODE}).")
    parser.add_argument("--top-k", type=int, default=None,
                        help=f"Chunks que recibe el modelo (por defecto {config.TOP_K} con rerank y "
                             f"{config.TOP_K_SIN_RERANK} con los demás modos).")
    parser.add_argument("--provider", choices=list(config.PROVIDERS),
                        help="Usar solo este proveedor, sin failover. "
                             f"Por defecto se prueban en orden: {', '.join(config.PROVIDER_ORDER)}.")
    parser.add_argument("--sin-guardrails", action="store_true",
                        help="Apaga las compuertas de seguridad (solo para pruebas).")
    parser.add_argument("-v", "--verbose", action="store_true",
                        help="Más detalle en stderr (proveedor usado, reintentos, tiempos).")
    return parser.parse_args(argv)


def read_question(args: argparse.Namespace) -> str:
    """La pregunta del argumento o, si no hay, de la entrada estándar."""
    if args.question is not None:
        return args.question
    if sys.stdin.isatty():
        raise ConsultaInvalidaError("Falta la pregunta: pasala como argumento o por la entrada estándar.")
    return sys.stdin.read()


# Cada error tipado: (status en metrics.jsonl, código de salida, texto para stderr).
# El orden importa: se toma la primera clase que coincide.
ERRORS = [
    (ConsultaInvalidaError, "consulta_invalida", EXIT_INVALID_INPUT, "consulta inválida"),
    (ServicioNoDisponibleError, "servicio_no_disponible", EXIT_UNAVAILABLE, "servicio no disponible"),
    (ContratoInvalidoError, "contrato_invalido", EXIT_BAD_CONTRACT, "contrato inválido"),
    (CredencialesInvalidasError, "credenciales_invalidas", EXIT_CONFIG, "credenciales"),
    (config.ConfigError, "config_error", EXIT_CONFIG, "configuración"),
]


class RequestIdFilter(logging.Filter):
    """Agrega el request_id a cada línea de log de esta ejecución."""

    def __init__(self, request_id: str) -> None:
        super().__init__()
        self.request_id = request_id

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = self.request_id
        return True


def main(argv: list[str] | None = None) -> int:
    # La consola de Windows no usa UTF-8 por defecto (cp1252): sin esto, una tilde o un símbolo
    # en el JSON harían fallar el print (hallazgo de la fase 0).
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")

    args = parse_args(argv)
    start = time.perf_counter()

    request_id = uuid.uuid4().hex
    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        stream=sys.stderr,
        format="%(levelname)s [%(request_id).8s] %(message)s",
    )
    for handler in logging.getLogger().handlers:
        handler.addFilter(RequestIdFilter(request_id))
    # Los SDK (httpx, chromadb) loguean cada request en INFO: con -v taparían lo nuestro.
    for noisy in ("httpx", "httpx2", "google_genai", "chromadb", "urllib3"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    # Sin sal no hay hash, y sin hash no se puede escribir la métrica: se verifica ANTES de gastar.
    try:
        config.get_hash_salt()
    except config.ConfigError as error:
        print(f"error: configuración: {error}", file=sys.stderr)
        return EXIT_CONFIG

    question = ""
    record_args = {"strategy": args.strategy, "mode": args.mode, "top_k": args.top_k,
                   "prompt_version": DEFAULT_VERSION}
    try:
        question = read_question(args)
        providers = [args.provider] if args.provider else None
        guard = None if args.sin_guardrails else build_guardrails()
        result = run(question, strategy=args.strategy, mode=args.mode, top_k=args.top_k, providers=providers,
                     guard=guard)
    except KeyboardInterrupt:
        print("interrumpido", file=sys.stderr)
        return 130
    except Exception as error:
        for error_class, status, exit_code, label in ERRORS:
            if isinstance(error, error_class):
                print(f"error: {label}: {error} [request_id {request_id[:8]}]", file=sys.stderr)
                is_pipeline = isinstance(error, PipelineError)
                metrics.append(metrics.build_record(
                    request_id=request_id, question=question, status=status,
                    latency_s=time.perf_counter() - start, **record_args,
                    calls=error.calls if is_pipeline else [],
                    retrieval=error.retrieval if is_pipeline else None,
                    guard_input=error.guard_input if is_pipeline else None,
                ))
                return exit_code
        logger.exception("error inesperado")
        return EXIT_UNEXPECTED

    metrics.append(metrics.build_record(
        request_id=request_id, question=question, status="ok", result=result,
        latency_s=time.perf_counter() - start, **record_args,
    ))
    print(result.output.model_dump_json(indent=2))
    logger.info("estrategia=%s proveedor=%s reintentos=%d llamadas=%d citados=%d abstención=%s "
                "seg=%.2f (retrieval %.2f · generación %.2f)",
                args.strategy, result.provider, result.validation_retries, len(result.calls),
                len(result.output.chunks_related), result.abstained, result.latency_s,
                result.retrieval.latency_s if result.retrieval else 0.0,   # None si bloqueó la entrada
                result.generation_latency_s)
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
