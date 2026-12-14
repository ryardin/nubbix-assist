"""Embeddings y tokenizer del modelo, detrás de una interfaz propia (L1).

L1, "Una regla que no admite excepciones": el resto del sistema no sabe qué modelo genera los
vectores; usa estas funciones. Si mañana se cambia de proveedor, se cambia este archivo (y se
re-embeddea todo el corpus), no la ingesta ni el retriever.

- embeddear(textos, input_type): vectores + tokens consumidos + latencia. Llama a la API.
- tokenizar(texto) / contar_tokens(texto): el tokenizer DEL MISMO MODELO (L2, "Medir en tokens,
  no en palabras"). Corre localmente, sin llamar a la API (decisión del 2026-12-14).

Modelo actual: Voyage AI voyage-4 (config.EMBEDDING).
"""

import hashlib
import hmac
import json
import logging
import time
from dataclasses import dataclass

import voyageai

from src import config

logger = logging.getLogger(__name__)

# Lote de textos por llamada a la API. Voyage acepta hasta 1000 textos por llamada; con un
# corpus de ~30 chunks entra todo en una sola, y el lote solo importa si el corpus crece.
TAMANIO_LOTE = 128

INPUT_TYPES = (config.EMBEDDING["input_type_document"], config.EMBEDDING["input_type_query"])

_cliente: voyageai.Client | None = None


def _get_cliente() -> voyageai.Client:
    """Cliente de Voyage, creado una sola vez por proceso.

    max_retries=1: mismo criterio que los LLM (config.MAX_RETRIES). Una ingesta que falla se
    vuelve a correr; una consulta no debería esperar varios reintentos.
    """
    global _cliente
    if _cliente is None:
        _cliente = voyageai.Client(
            api_key=config.get_embedding_api_key(),
            max_retries=config.MAX_RETRIES,
            timeout=config.TIMEOUT_S,
        )
    return _cliente


# --------------------------------------------------------------------------- #
# Tokenizer del modelo (local)
# --------------------------------------------------------------------------- #
def tokenizar(texto: str) -> list[tuple[int, int]]:
    """Offsets (inicio, fin) en CARACTERES de cada token del texto.

    Con los offsets se corta el texto original en lugar de decodificar tokens sueltos, que puede
    romper caracteres acentuados (L2, "Estrategia 2: ventana deslizante").
    """
    encoding = _get_cliente().tokenize([texto], model=config.EMBEDDING["model"])[0]
    return list(encoding.offsets)


def contar_tokens(texto: str) -> int:
    """Cantidad de tokens del texto, con el tokenizer del modelo de embeddings."""
    return len(tokenizar(texto))


# --------------------------------------------------------------------------- #
# Embeddings (API)
# --------------------------------------------------------------------------- #
@dataclass
class ResultadoEmbedding:
    """Vectores de una llamada a embeddear(), en el mismo orden que los textos."""

    vectores: list[list[float]]
    tokens: int          # Tokens facturados (para metrics / pricing.yaml)
    latency_s: float
    model: str


def embeddear(textos: list[str], input_type: str) -> ResultadoEmbedding:
    """Embeddea los textos con el modelo del sistema.

    `input_type`: "document" al indexar el corpus, "query" al embeddear una pregunta. Voyage
    antepone un prompt distinto en cada caso; mezclarlos empeora el retrieval.
    Verifica que cada vector tenga la dimensión configurada: un vector de otra dimensión es de
    otro espacio, y la base no se daría cuenta (L3, "Lo que la base no sabe").
    """
    if input_type not in INPUT_TYPES:
        raise ValueError(f"input_type='{input_type}' no es válido. Opciones: {', '.join(INPUT_TYPES)}.")
    if not textos:
        return ResultadoEmbedding(vectores=[], tokens=0, latency_s=0.0, model=config.EMBEDDING["model"])

    cliente = _get_cliente()
    modelo, dimension = config.EMBEDDING["model"], config.EMBEDDING["dimension"]
    vectores: list[list[float]] = []
    tokens = 0
    inicio = time.perf_counter()

    for i in range(0, len(textos), TAMANIO_LOTE):
        lote = textos[i:i + TAMANIO_LOTE]
        respuesta = cliente.embed(lote, model=modelo, input_type=input_type, output_dimension=dimension)
        if len(respuesta.embeddings) != len(lote):
            raise RuntimeError(f"Voyage devolvió {len(respuesta.embeddings)} vectores para {len(lote)} textos.")
        vectores.extend(respuesta.embeddings)
        tokens += respuesta.total_tokens

    malos = {len(v) for v in vectores if len(v) != dimension}
    if malos:
        raise RuntimeError(f"Vectores de dimensión {sorted(malos)}; se esperaba {dimension} ({modelo}).")

    latencia = round(time.perf_counter() - inicio, 3)
    logger.info("Embeddings: %d textos (%s), %d tokens, %.2f s", len(textos), input_type, tokens, latencia)
    return ResultadoEmbedding(vectores=vectores, tokens=tokens, latency_s=latencia, model=modelo)


# --------------------------------------------------------------------------- #
# Caché en disco (solo a pedido: evals y pruebas) — decisión del 2026-12-14
# --------------------------------------------------------------------------- #
# Motivo: sin medio de pago, Voyage limita a 3 requests y 10K tokens por minuto. La misma
# pregunta del golden se consulta con varias estrategias, modos y proveedores: su vector es el
# mismo (mismo modelo), así que se embeddea una sola vez. L5 recomienda cachear en los evals.
#
# Amenaza D: la caché NUNCA se activa desde la CLI (una pregunta real de un empleado no queda
# en disco), y la clave es un HMAC con la sal de GUARD_HASH_SALT, nunca el texto: si el archivo
# se filtra, no se pueden leer las preguntas ni probar preguntas candidatas sin la sal.
CACHE_FILE = config.PROJECT_ROOT / "data" / "cache" / "embeddings.jsonl"

_cache: dict[str, list[float]] | None = None


def _clave(texto: str, input_type: str) -> str:
    """HMAC del texto junto con modelo, dimensión e input_type: si cambia alguno, cambia la clave."""
    material = f"{config.EMBEDDING['model']}|{config.EMBEDDING['dimension']}|{input_type}|{texto}"
    return hmac.new(config.get_hash_salt(), material.encode("utf-8"), hashlib.sha256).hexdigest()


def _cargar_cache() -> dict[str, list[float]]:
    global _cache
    if _cache is None:
        _cache = {}
        if CACHE_FILE.exists():
            with open(CACHE_FILE, encoding="utf-8") as file:
                for linea in file:
                    registro = json.loads(linea)
                    _cache[registro["k"]] = registro["v"]
    return _cache


def embeddear_con_cache(textos: list[str], input_type: str) -> ResultadoEmbedding:
    """Como embeddear(), pero reutiliza los vectores ya calculados y embeddea los que faltan en UN lote.

    `tokens` cuenta solo lo que se pidió a la API en esta llamada (lo que realmente se gasta).
    """
    cache = _cargar_cache()
    claves = [_clave(t, input_type) for t in textos]
    faltan = list(dict.fromkeys(t for t, k in zip(textos, claves) if k not in cache))
    nuevos = embeddear(faltan, input_type) if faltan else None
    if nuevos is not None:
        CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(CACHE_FILE, "a", encoding="utf-8", newline="\n") as file:
            for texto, vector in zip(faltan, nuevos.vectores):
                clave = _clave(texto, input_type)
                cache[clave] = vector
                file.write(json.dumps({"k": clave, "v": vector}) + "\n")
    logger.info("Caché de embeddings: %d de %d textos ya estaban", len(textos) - len(faltan), len(textos))
    return ResultadoEmbedding(
        vectores=[cache[k] for k in claves],
        tokens=nuevos.tokens if nuevos else 0,
        latency_s=nuevos.latency_s if nuevos else 0.0,
        model=config.EMBEDDING["model"],
    )
