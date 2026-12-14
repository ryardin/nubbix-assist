"""Validación de citas y armado del contrato a partir de la respuesta del LLM.

L5, "Chequeos deterministas": verificar que cada cita apunta a un fragmento que efectivamente
estaba en el contexto. Es un chequeo sin juez: se hace en cada consulta, no solo en los evals.

Reglas (docs/decisiones.md, fase 2):
  1. Una respuesta que no se abstiene tiene al menos una cita en línea [chunk_id].
  2. Cada cita del texto es uno de los chunks recuperados en esta consulta.
  3. chunks_used coincide con las citas del texto.
  4. La abstención es EXACTAMENTE la frase fija, sin citas y con chunks_used vacío.

Si una regla falla, el pipeline reintenta con el mensaje de CitasInvalidasError.feedback, que
nunca repite texto escrito por el modelo (ni los ids inventados): mismo principio que
validation_feedback del PI_1, para no reinyectar texto no confiable en el system.
"""

import re

from src import vector_store
from src.schemas import ChunkRef, RAGAnswer, RAGResponse

# Una cita: [source::estrategia::nn], por ejemplo [hr_policies.md::seccion::00] o
# [it_manual.md::fijo-100-25::03]. Sin espacios ni corchetes adentro.
_CITA = re.compile(r"\[([^\[\]\s]+::[^\[\]\s]+::\d+)\]")


class CitasInvalidasError(Exception):
    """La respuesta cumple el schema, pero sus citas no son válidas para esta consulta."""

    def __init__(self, problemas: list[tuple[str, str]]) -> None:
        # (código, mensaje): el código va a los logs y métricas; el mensaje, al reintento.
        self.problemas = problemas
        super().__init__(", ".join(codigo for codigo, _ in problemas))

    @property
    def codigos(self) -> list[str]:
        return [codigo for codigo, _ in self.problemas]

    @property
    def feedback(self) -> str:
        lineas = "\n".join(f"- {mensaje}" for _, mensaje in self.problemas)
        return (
            "\n\n## Corrección\n"
            "Tu respuesta anterior no cumplió las reglas de citas. Volvé a llamar a la herramienta "
            "corrigiendo esto:\n" + lineas
        )


def citas_en_texto(texto: str) -> list[str]:
    """Ids citados en el texto, en orden de aparición y sin repetir."""
    return list(dict.fromkeys(_CITA.findall(texto)))


def es_abstencion(respuesta: RAGAnswer, frase: str) -> bool:
    """¿La respuesta es la frase de abstención? Comparación exacta (sin juez, L5)."""
    return respuesta.system_answer.strip() == frase.strip()


def validar_citas(respuesta: RAGAnswer, ids_recuperados: list[str], frase_abstencion: str) -> None:
    """Lanza CitasInvalidasError si la respuesta no cumple las 4 reglas."""
    citas = citas_en_texto(respuesta.system_answer)
    usados = list(dict.fromkeys(respuesta.chunks_used))
    problemas: list[tuple[str, str]] = []

    if es_abstencion(respuesta, frase_abstencion):
        if usados:
            problemas.append(("abstencion_con_chunks",
                              "si usás la frase de abstención, chunks_used tiene que estar vacío."))
        if problemas:
            raise CitasInvalidasError(problemas)
        return

    if frase_abstencion.strip() in respuesta.system_answer and not citas:
        problemas.append(("abstencion_con_texto",
                          "para abstenerte, system_answer tiene que ser EXACTAMENTE la frase de abstención, "
                          "sin texto adicional."))
    if not citas:
        problemas.append(("sin_citas",
                          "system_answer no tiene citas en línea: cada dato tiene que llevar, a continuación, "
                          "el id de su fragmento entre corchetes, por ejemplo [id]."))
    inventadas = [c for c in citas if c not in ids_recuperados]
    if inventadas:
        # Se informa cuántas, no cuáles: los ids inventados son texto del modelo.
        problemas.append(("cita_inexistente",
                          f"citaste {len(inventadas)} id(s) que no están entre los fragmentos de esta consulta: "
                          "usá solo los ids de las etiquetas <chunk id=\"...\">."))
    if citas and set(usados) != set(citas):
        problemas.append(("chunks_used_distinto",
                          "chunks_used tiene que listar exactamente los ids que citaste en system_answer, sin repetir."))
    if problemas:
        raise CitasInvalidasError(problemas)


def armar_respuesta(pregunta: str, respuesta: RAGAnswer, recuperados: list[vector_store.Resultado]) -> RAGResponse:
    """Contrato público: chunks_related = los chunks CITADOS en el texto, en orden de cita.

    Se llama después de validar_citas: cada cita existe entre los recuperados.
    """
    por_id = {r.id: r for r in recuperados}
    relacionados = [
        ChunkRef(
            chunk_id=chunk_id,
            source=por_id[chunk_id].metadatos["source"],
            section=por_id[chunk_id].metadatos["section"],
            strategy=por_id[chunk_id].metadatos["strategy"],
            content=por_id[chunk_id].texto,
            score=por_id[chunk_id].similitud,
        )
        for chunk_id in citas_en_texto(respuesta.system_answer)
    ]
    return RAGResponse(user_question=pregunta, system_answer=respuesta.system_answer, chunks_related=relacionados)
