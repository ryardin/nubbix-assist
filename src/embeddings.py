"""Embeddings y tokenizer del modelo, detrás de una interfaz propia (L1).

L1, "Una regla que no admite excepciones": el resto del sistema no sabe qué modelo genera los
vectores; usa estas funciones. Si mañana se cambia de proveedor, se cambia este archivo (y se
re-embeddea todo el corpus), no la ingesta ni el retriever.

- embeddear(textos, input_type): vectores + tokens consumidos + latencia. Llama a la API.
- tokenizar(texto) / contar_tokens(texto): el tokenizer DEL MISMO MODELO (L2, "Medir en tokens,
  no en palabras"). Corre localmente, sin llamar a la API (decisión del 2026-12-14).

Modelo actual: Voyage AI voyage-4 (config.EMBEDDING).
"""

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
