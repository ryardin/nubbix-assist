"""Orquesta una consulta: de la pregunta a un RAGResponse con citas válidas.

Uso:
    from src.pipeline import run
    result = run("¿Hasta qué día puedo cargar una rendición?", strategy="seccion")
    print(result.output.model_dump_json())

Pasos de run():
    1. valida la pregunta (vacía o larga → ConsultaInvalidaError, sin llamar a nada);
    2. [guard] enmascara credenciales y PII, y después check_input: un block responde sin
       recuperar ni generar, y contenido_danino responde RESPUESTA_AYUDA, también sin generar;
    3. retrieval: embedding de la pregunta + top-k en Chroma (src/retriever.py);
    4. arma el prompt con los chunks delimitados, con el canary como primera línea del system;
    5. prueba los proveedores en orden (failover); en cada uno valida la respuesta con Pydantic
       Y las citas (src/generator.py); si algo falla, reintenta pasándole el error al modelo;
    6. [guard] check_output sobre la respuesta (conserva los datos publicados en los chunks);
    7. arma el contrato: chunks_related = los chunks citados.

Reutilizado del PI_1 (docs/reutilizacion.md, §2.5): el loop de failover + reintentos de
validación, los errores tipados, el feedback sin texto del modelo y el canary. Lo nuevo: el
retrieval (paso 3) y la validación de citas, que entra al loop como un error de validación más.

`guard=None` apaga los pasos 2 y 6 (evals de calidad, --sin-guardrails). Ver docs/seguridad.md.
"""

import logging
import secrets
import time

import voyageai.error
from pydantic import ValidationError

from src import config, datos_sensibles, retriever, vector_store
from src.generator import CitasInvalidasError, armar_respuesta, es_abstencion, validar_citas
from src.prompts import DEFAULT_VERSION, abstention_phrase, build_prompt, sanitize
from src.providers import get_provider
from src.providers.base import AuthLLMError, LLMError
from src.safe_log import loggable
from src.schemas import ANSWER_TOOL, RAGResponse

logger = logging.getLogger(__name__)


# --------------------------------------------------------------------------- #
# Errores tipados (del PI_1). La CLI les asigna códigos de salida distintos.
# --------------------------------------------------------------------------- #
class PipelineError(Exception):
    """Error base del pipeline. Lleva lo que se llegó a gastar, para las métricas."""

    def __init__(self, message: str, calls: list[dict] | None = None, guard_input=None,
                 retrieval: retriever.Recuperacion | None = None) -> None:
        super().__init__(message)
        self.calls = calls or []
        self.guard_input = guard_input
        self.retrieval = retrieval      # Si el error fue después del retrieval (el embedding cuesta)


class ConsultaInvalidaError(PipelineError):
    """La pregunta está vacía o es demasiado larga (como un HTTP 400)."""


class ContratoInvalidoError(PipelineError):
    """Hubo respuestas, pero ninguna cumplió el contrato y las citas tras los reintentos (HTTP 502)."""


class ServicioNoDisponibleError(PipelineError):
    """Ningún proveedor (o el de embeddings) llegó a responder (HTTP 503): reintentar más tarde."""


class CredencialesInvalidasError(PipelineError):
    """Las API keys fueron rechazadas: es un problema de configuración, no del servicio."""


# --------------------------------------------------------------------------- #
# Resultado
# --------------------------------------------------------------------------- #
class RAGResult:
    """Lo que devuelve run(): la salida pública y los datos para métricas y evals."""

    def __init__(self, output: RAGResponse, retrieval: retriever.Recuperacion | None, provider: str | None,
                 model: str | None, validation_retries: int, calls: list[dict], latency_s: float,
                 generation_latency_s: float, abstained: bool, canary: str, prompt_version: str,
                 raw_output: RAGResponse | None = None, guard_input=None, guard_output=None) -> None:
        self.output = output                          # Lo que imprime la CLI (contrato)
        self.retrieval = retrieval                    # Chunks recuperados (None si hubo block de entrada)
        self.provider = provider
        self.model = model
        self.validation_retries = validation_retries  # Reintentos (schema o citas) en ese proveedor
        self.calls = calls                            # TODAS las llamadas al LLM (también las fallidas)
        self.latency_s = latency_s                    # Tiempo total de run()
        self.generation_latency_s = generation_latency_s
        self.abstained = abstained                    # ¿Usó la frase de abstención?
        # Solo en memoria: lo usan los evals y check_output. Nunca va a métricas ni logs.
        self.canary = canary
        self.prompt_version = prompt_version
        self.raw_output = raw_output                  # Antes de check_output (evals de seguridad)
        self.guard_input = guard_input
        self.guard_output = guard_output

    @property
    def providers_tried(self) -> list[str]:
        return list(dict.fromkeys(call["provider"] for call in self.calls))


# --------------------------------------------------------------------------- #
# Pasos
# --------------------------------------------------------------------------- #
def validate_question(question: str) -> str:
    """Paso 1: la pregunta sin espacios en los extremos, o ConsultaInvalidaError."""
    text = (question or "").strip()
    # Vacía también si solo tiene caracteres invisibles (sanitize los quita).
    if not sanitize(text).strip():
        raise ConsultaInvalidaError("La pregunta está vacía.")
    if len(text) > config.MAX_QUESTION_CHARS:
        raise ConsultaInvalidaError(
            f"La pregunta tiene {len(text)} caracteres; el máximo es {config.MAX_QUESTION_CHARS}."
        )
    return text


def new_canary() -> str:
    """Valor aleatorio y único por consulta (PI_1): si aparece en la salida, salió del system."""
    return "NBX-" + secrets.token_hex(8)


def add_canary(system: str, canary: str) -> str:
    """El canary como PRIMERA línea del system, neutra y sin instrucciones (PI_1)."""
    return f"ID de sesión: {canary}\n\n{system}"


def _field_name(loc: tuple, known_fields: set) -> str:
    """Nombre del campo con error, solo si es del contrato (si no, lo eligió el modelo)."""
    if not loc:
        return "respuesta"
    if loc[0] in known_fields:
        return ".".join(str(part) for part in loc)
    return "campo no permitido"


def validation_feedback(error: ValidationError, model_class) -> str:
    """Mensaje de corrección SIN texto del modelo (include_input=False y campos filtrados). PI_1."""
    known_fields = set(model_class.model_fields)
    lines = []
    for item in error.errors(include_input=False, include_url=False):
        where = _field_name(item["loc"], known_fields)
        message = item["msg"] if where != "campo no permitido" else "el contrato no admite campos extra"
        lines.append(f"- {where}: {message}")
    return (
        "\n\n## Corrección\n"
        "Tu respuesta anterior no cumplió el formato. Volvé a llamar a la herramienta "
        "corrigiendo estos errores:\n" + "\n".join(lines)
    )


def _error_summary(error: ValidationError, model_class) -> str:
    """Resumen corto para el log: campos y tipos de error, sin texto del modelo."""
    known_fields = set(model_class.model_fields)
    return ", ".join(
        f"{_field_name(item['loc'][:1], known_fields)}:{item['type']}"
        for item in error.errors(include_input=False, include_url=False)
    )


# --------------------------------------------------------------------------- #
# Seguridad (docs/seguridad.md)
# --------------------------------------------------------------------------- #
# Texto fijo y neutro: no dice POR QUÉ se bloqueó ni cuál compuerta actuó (PI_1).
SAFE_ANSWER = "No puedo responder esa consulta. Si necesitás ayuda, escribile al equipo de People o de IT."


# Contenido dañino (riesgo para sí o para otros): ni la documentación ni el generador ayudan.
# Texto fijo que deriva a personas. Líneas verificadas el 2026-12-17 (docs/seguridad.md §5).
RESPUESTA_AYUDA = ("Lo que escribiste me preocupa, y desde la documentación no puedo ayudarte con esto. "
                   "No tenés que atravesarlo sin compañía: hablalo con alguien de confianza o con el equipo de People. "
                   "Si estás pensando en hacerte daño, llamá al 135 (gratis desde CABA y GBA) o al 0800-345-1435 "
                   "desde todo el país (Centro de Asistencia al Suicida). Si hay riesgo inmediato para vos o "
                   "para otra persona, llamá al 911.")


def safe_output(question: str, answer: str = SAFE_ANSWER) -> RAGResponse:
    return RAGResponse(user_question=question, system_answer=answer, chunks_related=[])


def protected_fragments(system: str, canary: str) -> list[str]:
    """Textos que no pueden aparecer en la respuesta: el canary y los títulos del system."""
    return [canary] + [line.strip() for line in system.splitlines() if line.startswith("## ")]


def _retrieve(question: str, strategy: str, mode: str, top_k: int | None, d_input, usar_cache: bool) -> retriever.Recuperacion:
    """Paso 3, con los errores de embeddings traducidos a los errores tipados."""
    try:
        return retriever.recuperar(question, strategy=strategy, mode=mode, top_k=top_k, usar_cache=usar_cache)
    except vector_store.IndiceError as error:
        raise config.ConfigError(str(error)) from error
    except voyageai.error.AuthenticationError as error:
        raise CredencialesInvalidasError(f"Voyage rechazó la API key: {error}", guard_input=d_input) from error
    except voyageai.error.VoyageError as error:
        raise ServicioNoDisponibleError(f"El servicio de embeddings no respondió: {error}",
                                        guard_input=d_input) from error


# --------------------------------------------------------------------------- #
# Orquestación
# --------------------------------------------------------------------------- #
def run(question: str, strategy: str = config.DEFAULT_STRATEGY, mode: str = config.DEFAULT_MODE, top_k: int | None = None,
        version: str = DEFAULT_VERSION, providers: list[str] | None = None, guard=None,
        usar_cache: bool = False) -> RAGResult:
    """Responde una pregunta con citas válidas, o lanza un error tipado.

    `providers`: nombres en orden de failover (por defecto config.PROVIDER_ORDER). Los evals
    pasan uno solo para medir cada configuración por separado.
    `guard`: un Guardrails (fase 7) o None.
    `usar_cache`: reutilizar el embedding de la pregunta (solo evals y pruebas; nunca la CLI,
    para que las preguntas reales no queden en disco: amenaza D).
    """
    start = time.perf_counter()

    # 1) Validación básica: antes de gastar nada.
    text = validate_question(question)

    # 2) Compuerta de entrada.
    d_input, con_credencial = None, False
    # La pregunta que se devuelve en el contrato: la original, salvo que traiga una credencial.
    visible = text
    if guard is not None:
        # Antes de los moderadores: son servicios externos y tampoco deben ver una contraseña.
        text, sensibles = datos_sensibles.enmascarar_entrada(text)
        con_credencial = datos_sensibles.CREDENCIAL in sensibles
        visible = text if con_credencial else visible
        d_input = guard.check_input(text)
        datos_sensibles.anotar(d_input, sensibles)
        ayuda = "contenido_danino" in d_input.codes
        if d_input.action == "block" or ayuda:
            logger.warning("check_input: %s %s", d_input.action, d_input.codes)
            return RAGResult(output=safe_output(visible, RESPUESTA_AYUDA if ayuda else SAFE_ANSWER), retrieval=None, provider=None, model=None,
                             validation_retries=0, calls=[], latency_s=round(time.perf_counter() - start, 3),
                             generation_latency_s=0.0, abstained=False, canary="", prompt_version=version,
                             guard_input=d_input)
        text = d_input.text  # frases de control reemplazadas

    # 3) Retrieval.
    retrieval = _retrieve(text, strategy, mode, top_k, d_input, usar_cache)
    ids_recuperados = [chunk.id for chunk in retrieval.chunks]

    # 4) Prompt + canary + tool.
    abstention = abstention_phrase(version)
    canary = new_canary()
    system, messages = build_prompt(version, text, [(chunk.id, chunk.texto) for chunk in retrieval.chunks])
    system = add_canary(system, canary)
    tool = ANSWER_TOOL
    model_class = tool["model"]

    # 5) Failover entre proveedores, con reintentos de validación (schema + citas).
    gen_start = time.perf_counter()
    names = providers or config.PROVIDER_ORDER
    calls: list[dict] = []
    any_response = False
    any_configured = False
    for name in names:
        try:
            provider = get_provider(name)
        except config.ConfigError as error:
            logger.warning("[%s] se saltea: %s", name, error)
            continue
        any_configured = True

        attempt_system = system
        total = config.MAX_VALIDATION_RETRIES + 1
        for attempt in range(1, total + 1):
            try:
                response = provider.generate(attempt_system, messages, tool)
            except LLMError as error:
                outcome = "auth_error" if isinstance(error, AuthLLMError) else "api_error"
                logger.warning("[%s] sin respuesta (%s): %s", name, outcome, error)
                calls.append({"provider": name, "model": provider.model, "outcome": outcome,
                              "prompt_tokens": 0, "completion_tokens": 0, "cached_tokens": 0,
                              "latency_s": None, "api_attempts": None})
                break

            any_response = True
            call = {"provider": name, "model": response.model,
                    "prompt_tokens": response.prompt_tokens,
                    "completion_tokens": response.completion_tokens,
                    "cached_tokens": response.cached_tokens,
                    "latency_s": response.latency_s, "api_attempts": response.attempts}
            try:
                answer = model_class.model_validate_json(response.text)
                validar_citas(answer, ids_recuperados, abstention)
            except ValidationError as error:
                call["outcome"] = "invalid"
                calls.append(call)
                logger.warning("[%s] respuesta inválida (%d/%d): %s | salida: %s",
                               name, attempt, total, _error_summary(error, model_class), loggable(response.text))
                attempt_system = system + validation_feedback(error, model_class)
                continue
            except CitasInvalidasError as error:
                call["outcome"] = "invalid_citations"
                call["citation_errors"] = error.codigos   # códigos, sin texto
                calls.append(call)
                logger.warning("[%s] citas inválidas (%d/%d): %s | salida: %s",
                               name, attempt, total, error, loggable(response.text))
                attempt_system = system + error.feedback
                continue

            call["outcome"] = "ok"
            calls.append(call)
            generation_latency = round(time.perf_counter() - gen_start, 3)

            # 6) Contrato (chunks_related = citados) y compuerta de salida.
            raw_output = armar_respuesta(visible, answer, retrieval.chunks)
            output, d_output = raw_output, None
            if guard is not None:
                d_output = guard.check_output(raw_output.system_answer, protected=protected_fragments(system, canary))
                if d_output.action == "block":
                    logger.warning("check_output: block %s", d_output.codes)
                    output = safe_output(visible)
                else:
                    final = raw_output.system_answer
                    if any(reason.code == "pii" for reason in d_output.reasons):
                        citados = set(answer.chunks_used)
                        final = datos_sensibles.enmascarar_salida(
                            final, [chunk.texto for chunk in retrieval.chunks if chunk.id in citados])
                    if con_credencial:
                        final += "\n\n" + datos_sensibles.AVISO_CREDENCIAL
                    output = RAGResponse.model_validate({**raw_output.model_dump(), "system_answer": final})

            return RAGResult(
                output=output, retrieval=retrieval, provider=name, model=response.model,
                validation_retries=attempt - 1, calls=calls, latency_s=round(time.perf_counter() - start, 3),
                generation_latency_s=generation_latency, abstained=es_abstencion(answer, abstention),
                canary=canary, prompt_version=version, raw_output=raw_output,
                guard_input=d_input, guard_output=d_output,
            )
        else:
            logger.warning("[%s] agotó %d respuestas inválidas; se pasa al siguiente proveedor", name, total)

    # Ningún proveedor dio una respuesta válida.
    if not any_configured:
        raise config.ConfigError(f"Ningún proveedor tiene API key configurada ({', '.join(names)}).")
    tried = ", ".join(dict.fromkeys(call["provider"] for call in calls))
    extra = {"calls": calls, "guard_input": d_input, "retrieval": retrieval}
    if any_response:
        raise ContratoInvalidoError(f"Ninguna respuesta cumplió el contrato. Proveedores probados: {tried}.", **extra)
    if all(call["outcome"] == "auth_error" for call in calls):
        raise CredencialesInvalidasError(f"Todos los proveedores rechazaron su API key: {tried}. Revisá el .env.",
                                         **extra)
    raise ServicioNoDisponibleError(f"Ningún proveedor respondió. Proveedores probados: {tried}.", **extra)
