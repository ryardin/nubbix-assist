"""Configuración del servicio: credenciales, modelos, parámetros del RAG y entorno.

Las API keys se leen del archivo .env (que NUNCA se sube al repositorio).
Los parámetros están acá, en un solo lugar, con la justificación de cada valor.
El entorno (NUBBIX_ENV) decide si los logs pueden mostrar texto crudo.

Reutilizado del PI_1 (ver docs/reutilizacion.md, §2.3): proveedores de LLM, parámetros
comunes, failover, entorno y sal de los hashes. Nuevo en PI_2: embeddings, rutas del corpus
y del índice, chunking y retrieval.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

# Raíz del proyecto, calculada desde la ubicación de este archivo (src/config.py).
# Así las rutas funcionan en cualquier máquina, sin depender de C:\dev\... ni de
# la carpeta desde la que se ejecute el programa.
PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Carga las variables del .env como variables de entorno.
# Si una variable ya existe en el sistema, se respeta la del sistema.
load_dotenv(PROJECT_ROOT / ".env")


class ConfigError(Exception):
    """Error de configuración: falta una API key, proveedor desconocido, etc."""


# --------------------------------------------------------------------------- #
# Rutas
# --------------------------------------------------------------------------- #
CORPUS_DIR = PROJECT_ROOT / "data" / "corpus"   # Los 3 documentos de Nubbix, SIN modificar
CHROMA_DIR = PROJECT_ROOT / "data" / "chroma"   # Índice persistido (no se sube: se reconstruye)


# --------------------------------------------------------------------------- #
# Embeddings (L1) — decidido el 2026-12-14, ver docs/decisiones.md
# --------------------------------------------------------------------------- #
# Voyage AI voyage-4: Anthropic no tiene embeddings propios y recomienda Voyage; 200M tokens
# gratis (el corpus mide 2.191). Multilingüe, 32K de contexto (no trunca como MiniLM) y
# vectores normalizados (coseno = producto punto).
# L1: "El corpus y las consultas se embeddean siempre con el mismo modelo y la misma cantidad
# de dimensiones. Si se cambia de modelo, se re-embeddea todo el corpus." Por eso el modelo y
# la dimensión se guardan también en los metadatos de cada colección de Chroma (fase 1).
EMBEDDING = {
    "provider": "voyage",
    "api_key_env": "VOYAGE_API_KEY",
    "model": "voyage-4",
    # 1024 es el valor por defecto de voyage-4 (admite 256, 512, 1024 y 2048). Con ~30 chunks
    # la memoria no pesa: no hay motivo para achicarlo (L1, "Dimensiones y trade-offs").
    "dimension": 1024,
    # Voyage antepone un prompt distinto según sea documento o consulta: se usa "document" en
    # la ingesta y "query" al consultar. Omitirlo empeora el retrieval (documentación de Voyage).
    "input_type_document": "document",
    "input_type_query": "query",
}


# --------------------------------------------------------------------------- #
# Chunking (L2) — valores del plan (ESTRUCTURA.md); fijo se confirma en la fase 1
# --------------------------------------------------------------------------- #
# Estrategia A · fijo: ventana deslizante. 100/25 confirmado por el diagnóstico de la fase 1.
# 100 y no los 200 de la clase: las secciones miden 77–161 tokens; con 200 una ventana tomaría
# casi dos secciones y saldrían menos de 20 chunks.
FIJO_TOKENS = 100
FIJO_OVERLAP = 25
# Estrategia B · seccion: una sección `##` por chunk. Solo se parte (por bloques enteros) si
# supera este tope; con este corpus (máximo 161 tokens) no se parte ninguna.
SECCION_MAX_TOKENS = 350


# Nombre de cada configuración (colección de Chroma y prefijo de los IDs). La ingesta puede
# construir otras por parámetro; la consulta usa estas.
STRATEGIES = {
    "fijo": f"fijo-{FIJO_TOKENS}-{FIJO_OVERLAP}",
    "seccion": f"seccion-{SECCION_MAX_TOKENS}",
}
# Elegida con los evals de retrieval (fase 5, docs/decisiones.md): mismo recall@5 que fijo y mejor MRR.
DEFAULT_STRATEGY = "seccion"


# --------------------------------------------------------------------------- #
# Retrieval (L3)
# --------------------------------------------------------------------------- #
# Chunks que recibe el LLM, según el modo. Fase 9 (docs/decisiones.md, 2026-12-18): con el re-ranker,
# 3 chunks dan el mismo recall que 5 sin él, y la generación no empeora.
TOP_K = 3             # Modo rerank (el de producción)
TOP_K_SIN_RERANK = 5  # Modos vector, bm25 e hybrid, y respaldo si el re-ranker no responde
CANDIDATES_N = 20     # Candidatos que aporta cada buscador (vectorial y BM25) antes de fusionar
RRF_K = 60            # Constante de Reciprocal Rank Fusion (valor estándar, L3)

# Fase 9 (L4, docs/decisiones.md, 2026-12-18). Re-ranker gestionado de Voyage (modo rerank): pasó
# el criterio con k=3 en generación. Desde la fase 10 reordena los candidatos de la búsqueda híbrida.
RERANK = {"model": "rerank-2.5"}
# Query rewriting y multi-query: medidos en evals/run_tecnicas.py, NO pasaron el criterio y no
# entran al pipeline. Quedan para volver a medir con consultas reales.
CONSULTA = {"provider": "gemini", "max_tokens": 512, "variantes": 3}
MODES = ("vector", "bm25", "hybrid", "rerank")
# Fase 5: la híbrida no mejora más allá del ruido sobre la vectorial en seccion.
# Fases 9 y 10: rerank (híbrida + re-ranker, k=3) reemplaza a vector (k=5).
DEFAULT_MODE = "rerank"


def top_k_de(mode: str) -> int:
    """k por defecto de cada modo."""
    return TOP_K if mode == "rerank" else TOP_K_SIN_RERANK


# --------------------------------------------------------------------------- #
# Proveedores de LLM (reutilizado del PI_1)
# --------------------------------------------------------------------------- #
# Para cada proveedor: qué variable de entorno tiene su API key y qué modelo usamos.
# Modelos chicos y rápidos: en el PI_1 alcanzaron para una salida JSON corta; en PI_2 la
# respuesta con citas es más larga, y los max_tokens se vuelven a medir en la fase 2 con la
# primera consulta real.
#
# max_tokens es el máximo de tokens de SALIDA (razonamiento interno + JSON) por llamada. Es un
# tope: se pagan los tokens generados, no el máximo. Va por proveedor porque la restricción es
# solo de Groq. Medido en el PI_1 (2026-11-25): Gemini y Groq usaron entre 52 y 113 tokens de
# salida; un JSON de tamaño máximo ocupó 137 en Gemini, 135 en Groq y 246 en Anthropic.
PROVIDERS = {
    "gemini": {
        "api_key_env": "GEMINI_API_KEY",
        # flash-lite no usa razonamiento interno: en las pruebas del PI_1, flash (con razonamiento)
        # gastó ~10 veces más tokens y tardó bastante más para preguntas simples.
        "model": "gemini-3.5-flash-lite",
        "max_tokens": 2048,
    },
    "groq": {
        "api_key_env": "GROQ_API_KEY",
        # qwen3.8-27b respondió sin razonamiento interno y en menos de 1 segundo.
        "model": "qwen/qwen3.8-27b",
        # El nivel gratuito limita la salida a 1000 tokens por minuto: con 1024 respondía 429
        # ("Limit 1000, Requested 1024") en parte de los intentos.
        "max_tokens": 512,
    },
    "anthropic": {
        "api_key_env": "ANTHROPIC_API_KEY",
        # El modelo más chico y barato de Claude (USD 0,10 / 0,50 por millón de tokens).
        "model": "claude-haiku-5-5",
        # Razona antes de responder y eso también consume max_tokens: con 512, en el PI_1 las
        # llamadas con el ticket más largo se cortaron sin completar el JSON. Con 2048 usó 757.
        "max_tokens": 2048,
    },
}


# --------------------------------------------------------------------------- #
# Parámetros comunes a todos los proveedores
# --------------------------------------------------------------------------- #
# Son los mismos para los tres proveedores, para que la comparación en los evals sea justa.
# (max_tokens es la excepción: está en PROVIDERS, por proveedor.)

# temperature = 0: queremos respuestas consistentes (la misma pregunta debería dar la misma
# respuesta), no creatividad. Anthropic no acepta este parámetro.
TEMPERATURE = 0.0

# timeout = 20 s por llamada: la más lenta de las pruebas del PI_1 tardó ~17 s. Si un proveedor
# no responde en 20 s, conviene pasar al siguiente en lugar de seguir esperando.
TIMEOUT_S = 20.0

# max_retries = 1: ante un error transitorio se reintenta una sola vez por proveedor.
# Reintentar más suma espera para el usuario, y hay otros proveedores para responder.
MAX_RETRIES = 1


# --------------------------------------------------------------------------- #
# Pipeline: límites de la pregunta y de la validación
# --------------------------------------------------------------------------- #
# Largo máximo de la pregunta. Más larga → ConsultaInvalidaError, sin llamar al modelo.
# 2000 caracteres es lo que entra en Prompt Guard 86m (494 de 512 tokens, medido en el PI_1);
# una pregunta a un asistente de políticas es mucho más corta.
MAX_QUESTION_CHARS = 2000

# Reintentos por respuesta que no cumple el contrato (Pydantic o una cita inválida), POR
# proveedor: 2 reintentos = hasta 3 respuestas. En el PI_1, una salida inválida se corrigió al
# repetir la llamada; más reintentos suman espera y tokens, y queda el failover.
MAX_VALIDATION_RETRIES = 2


# --------------------------------------------------------------------------- #
# Cambio de proveedor (failover) y juez
# --------------------------------------------------------------------------- #
# Orden en que se prueban los proveedores si uno falla: primero los gratuitos, y el pago
# (Anthropic) como último recurso. El primero es el proveedor por defecto.
# Los evals NO usan esta lista: miden cada configuración por separado.
PROVIDER_ORDER = ["gemini", "groq", "anthropic"]

# Juez de faithfulness (L5): un proveedor DISTINTO del generador, para que el modelo no se
# evalúe a sí mismo. Decidido el 2026-12-14.
JUDGE_PROVIDER = "anthropic"


# --------------------------------------------------------------------------- #
# Entorno y logs (amenaza D: logs leídos por otros empleados)
# --------------------------------------------------------------------------- #
# Los logs NUNCA muestran texto crudo (pregunta, chunks, respuesta) salvo que se cumplan
# dos condiciones a la vez: un entorno que no sea producción Y LOG_RAW_TEXT=true.
# Con un solo flag, alcanzaría con olvidárselo prendido para filtrar datos en producción.
# Estas variables se leen al importar este módulo: una combinación prohibida frena el
# programa al arrancar, sin depender de que alguien se acuerde de llamar a una función.
ENVIRONMENTS = ("development", "staging", "production")


def _read_environment() -> str:
    """Lee NUBBIX_ENV. Si no está definida, asume producción (ante la duda, lo más seguro)."""
    value = os.getenv("NUBBIX_ENV", "").strip().lower()
    if not value:
        return "production"
    # Un valor mal escrito ("prod") es un error, no producción en silencio: así quien quiso
    # decir "development" se entera de por qué no ve el texto.
    if value not in ENVIRONMENTS:
        raise ConfigError(f"NUBBIX_ENV='{value}' no es válido. Opciones: {', '.join(ENVIRONMENTS)}.")
    return value


def _read_bool(name: str) -> bool:
    """Lee una variable true/false (sin distinguir mayúsculas). Si no está definida, es false."""
    value = os.getenv(name, "").strip().lower()
    if not value:
        return False
    if value not in ("true", "false"):
        raise ConfigError(f"{name}='{value}' no es válido. Opciones: true, false.")
    return value == "true"


def _read_log_raw_text(environment: str) -> bool:
    """Lee LOG_RAW_TEXT y lo rechaza en producción (no se ignora en silencio)."""
    enabled = _read_bool("LOG_RAW_TEXT")
    if enabled and environment == "production":
        raise ConfigError(
            "LOG_RAW_TEXT=true no está permitido en producción. Para ver el texto crudo, "
            "definí NUBBIX_ENV=development (o staging); si no está definida, se asume production."
        )
    return enabled


NUBBIX_ENV = _read_environment()
LOG_RAW_TEXT = _read_log_raw_text(NUBBIX_ENV)


# --------------------------------------------------------------------------- #
# Funciones de acceso
# --------------------------------------------------------------------------- #
def _require_env(env_var: str, what: str) -> str:
    """Devuelve el valor de una variable obligatoria, o un error claro si falta."""
    value = os.getenv(env_var, "").strip()
    if not value:
        raise ConfigError(
            f"Falta la variable {env_var} para usar {what}. "
            f"Copiá .env.example como .env y completá tu API key."
        )
    return value


def get_api_key(provider_name: str) -> str:
    """Devuelve la API key del proveedor de LLM, o un error claro si no está configurada."""
    return _require_env(PROVIDERS[provider_name]["api_key_env"], f"el proveedor '{provider_name}'")


def get_embedding_api_key() -> str:
    """Devuelve la API key del proveedor de embeddings (Voyage), o un error claro."""
    return _require_env(EMBEDDING["api_key_env"], f"los embeddings ({EMBEDDING['model']})")


# Mínimo de 32 caracteres: una sal corta ("abc") se adivina y no protege los hashes.
MIN_SALT_LENGTH = 32


def get_hash_salt() -> bytes:
    """Devuelve la sal secreta para los hashes de los logs (HMAC), o un error claro.

    No tiene valor por defecto: una sal escrita en un repositorio público no protege nada.
    Se lee recién cuando alguien necesita calcular un hash, igual que las API keys.
    """
    salt = os.getenv("GUARD_HASH_SALT", "").strip()
    if len(salt) < MIN_SALT_LENGTH:
        raise ConfigError(
            f"GUARD_HASH_SALT falta o tiene menos de {MIN_SALT_LENGTH} caracteres. Generá una con: "
            f'python -c "import secrets; print(secrets.token_hex(32))" y agregala al .env.'
        )
    return salt.encode("utf-8")
