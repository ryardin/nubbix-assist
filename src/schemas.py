"""Contrato del servicio: {user_question, system_answer, chunks_related}.

Patrón reutilizado del PI_1 (docs/reutilizacion.md, §2.8): modelos Pydantic con
extra="forbid", y la tool del LLM generada desde el modelo (una sola fuente de verdad para el
schema que ve el modelo y para la validación).

- RAGAnswer: lo que devuelve el LLM llamando a la tool ANSWER_TOOL.
- RAGResponse: el contrato PÚBLICO que imprime la CLI. `chunks_related` lo arma el sistema a
  partir de las citas del texto, nunca el modelo.

Las reglas que dependen de la consulta (que cada cita esté entre los chunks recuperados) no
pueden vivir en un modelo estático: están en src/generator.py (validar_citas).
"""

from pydantic import BaseModel, ConfigDict, Field


class RAGAnswer(BaseModel):
    """Respuesta del LLM: el texto con citas en línea y los ids que citó."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    # El prompt pide 1 a 4 oraciones; 1500 caracteres es el límite duro si no lo respeta.
    system_answer: str = Field(min_length=5, max_length=1500)
    # Los ids citados en system_answer, sin repetir. Vacío solo si se abstiene. El máximo es
    # holgado: nunca se recuperan más de 10 chunks.
    chunks_used: list[str] = Field(default_factory=list, max_length=10)


class ChunkRef(BaseModel):
    """Un chunk usado para responder, rastreable hasta su documento de origen."""

    model_config = ConfigDict(extra="forbid")

    chunk_id: str        # "hr_policies.md::seccion::00": el mismo id que aparece citado en el texto
    source: str          # Archivo de origen
    section: str         # Sección `##` (en `fijo`, donde empieza la ventana)
    strategy: str        # "fijo" | "seccion"
    content: str         # Texto del chunk, tal como lo recibió el LLM
    score: float         # Puntaje del modo: coseno, BM25, RRF o del re-ranker. ORDENA, no es una probabilidad (L1, L3, L4)


class RAGResponse(BaseModel):
    """Contrato público (consigna), con `section` y `strategy` como campos extra por chunk."""

    model_config = ConfigDict(extra="forbid")

    user_question: str
    system_answer: str
    chunks_related: list[ChunkRef]


# Tool que el modelo está OBLIGADO a llamar (tool calling forzado, como en el PI_1). Sus
# parámetros son el JSON Schema que Pydantic genera desde RAGAnswer. "model" no se envía al
# proveedor: es la clase con la que el pipeline valida la respuesta.
ANSWER_TOOL = {
    "name": "responder_con_citas",
    "description": "Entrega la respuesta a la pregunta del empleado, con las citas de los fragmentos usados.",
    "schema": RAGAnswer.model_json_schema(),
    "model": RAGAnswer,
}
