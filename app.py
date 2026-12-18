"""UI mínima de Nubbix Assist (fase 9, extra 3): una pregunta, la respuesta y sus citas navegables.

    streamlit run app.py          # abre http://127.0.0.1:8501 (solo esta máquina)

Es una capa de presentación: llama al mismo pipeline.run que la CLI, con guardrails y la
configuración de producción. Diseño y criterio en docs/decisiones.md (2026-12-18).

Reglas que cuida:
- No guarda preguntas: solo el último resultado en memoria (st.session_state) y la línea de
  metrics.jsonl con el hash, como la CLI (amenaza D). Nada que dependa de la pregunta se cachea.
- Todo texto que viene del modelo o de los documentos se ESCAPA antes de mostrarlo: Streamlit
  interpreta Markdown (GFM, con imágenes), y una imagen con URL externa la pide el navegador
  solo, con lo que lleve en la URL. Los únicos enlaces de la página son los internos de las citas.
- Solo escucha en 127.0.0.1 (.streamlit/config.toml).
"""

import re
import time
import uuid

import streamlit as st

from src import config, metrics
from src.generator import _CITA
from src.guard_setup import build_guardrails
from src.pipeline import (
    RESPUESTA_AYUDA,
    SAFE_ANSWER,
    ConsultaInvalidaError,
    ContratoInvalidoError,
    CredencialesInvalidasError,
    ServicioNoDisponibleError,
    run,
)
from src.prompts import DEFAULT_VERSION, abstention_phrase

# Mismos status que la CLI en metrics.jsonl; el texto es para el empleado, sin detalles técnicos.
ERRORES = [
    (ConsultaInvalidaError, "consulta_invalida", "La pregunta no es válida: revisá que no esté vacía ni sea demasiado larga."),
    (ServicioNoDisponibleError, "servicio_no_disponible", "El servicio no está disponible en este momento. Probá de nuevo en unos minutos."),
    (ContratoInvalidoError, "contrato_invalido", "No se pudo armar una respuesta con citas válidas. Probá reformular la pregunta."),
    (CredencialesInvalidasError, "credenciales_invalidas", "Hay un problema de configuración del servicio. Avisá al equipo que lo mantiene."),
    (config.ConfigError, "config_error", "Hay un problema de configuración del servicio. Avisá al equipo que lo mantiene."),
]

# Toda la puntuación ASCII que Markdown permite escapar con "\" (CommonMark). Incluye "$" (LaTeX)
# y ":" (íconos y colores de Streamlit).
_MARKDOWN = re.compile(r"([!\"#$%&'()*+,\-./:;<=>?@\[\\\]^_`{|}~])")


def escapar(texto: str) -> str:
    """Texto que se muestra tal cual: sin enlaces, imágenes, HTML ni formato. Respeta los saltos de línea."""
    return _MARKDOWN.sub(r"\\\1", texto).replace("\n", "  \n")


def ancla(n: int) -> str:
    return f"fuente-{n}"


def respuesta_con_citas(texto: str, numeros: dict[str, int]) -> str:
    """Escapa la respuesta y cambia cada [chunk_id] por un enlace interno [n] a su fuente."""
    partes, inicio = [], 0
    for m in _CITA.finditer(texto):
        partes.append(escapar(texto[inicio:m.start()]))
        n = numeros.get(m.group(1))
        partes.append(f"[\\[{n}\\]](#{ancla(n)})" if n else escapar(m.group(0)))
        inicio = m.end()
    partes.append(escapar(texto[inicio:]))
    return "".join(partes)


@st.cache_resource(show_spinner=False)
def guardrails():
    """Se arma una vez por proceso. No depende de la pregunta."""
    return build_guardrails()


def consultar(pregunta: str) -> dict:
    """Corre el pipeline y escribe la métrica. Devuelve lo que la página necesita mostrar."""
    request_id, inicio = uuid.uuid4().hex, time.perf_counter()
    registro = {"strategy": config.DEFAULT_STRATEGY, "mode": config.DEFAULT_MODE, "top_k": None,
                "prompt_version": DEFAULT_VERSION}
    try:
        config.get_hash_salt()   # sin sal no hay hash ni métrica: se verifica antes de gastar (como la CLI)
        r = run(pregunta, guard=guardrails())
    except Exception as error:
        for clase, status, mensaje in ERRORES:
            if isinstance(error, clase):
                metrics.append(metrics.build_record(
                    request_id=request_id, question=pregunta, status=status, source="ui",
                    latency_s=time.perf_counter() - inicio, **registro,
                    calls=getattr(error, "calls", None) or [], retrieval=getattr(error, "retrieval", None),
                    guard_input=getattr(error, "guard_input", None)))
                return {"error": mensaje, "request_id": request_id[:8]}
        raise
    metrics.append(metrics.build_record(request_id=request_id, question=pregunta, status="ok", source="ui",
                                        latency_s=time.perf_counter() - inicio, **registro, result=r))
    return {"respuesta": r.output, "abstuvo": r.abstained, "latencia_s": r.latency_s,
            "retrieval": r.retrieval, "request_id": request_id[:8]}


def mostrar(resultado: dict) -> None:
    if "error" in resultado:
        st.error(f"{resultado['error']} (código {resultado['request_id']})")
        return
    salida = resultado["respuesta"]
    texto = salida.system_answer
    fijas = {SAFE_ANSWER, RESPUESTA_AYUDA, abstention_phrase(DEFAULT_VERSION)}
    if resultado["abstuvo"] or texto.strip() in fijas:
        st.info(escapar(texto))
        return

    numeros = {c.chunk_id: n for n, c in enumerate(salida.chunks_related, start=1)}
    st.markdown(respuesta_con_citas(texto, numeros))
    rec = resultado["retrieval"]
    detalle = f"{resultado['latencia_s']:.1f} s · {rec.mode} · {len(rec.chunks)} fragmentos"
    if rec.rerank_respaldo:
        detalle += " · sin re-ranker (respaldo)"
    st.caption(escapar(detalle))

    st.divider()
    st.markdown("**Fuentes**")
    for n, chunk in enumerate(salida.chunks_related, start=1):
        st.subheader(f"\\[{n}\\] {escapar(chunk.source)} › {escapar(chunk.section)}", anchor=ancla(n), divider=False)
        st.caption(escapar(f"{chunk.chunk_id} · puntaje {chunk.score:.3f} (ordena, no es una probabilidad)"))
        with st.container(border=True):
            st.markdown(escapar(chunk.content))


def main() -> None:
    st.set_page_config(page_title="Nubbix Assist", layout="centered")
    st.title("Nubbix Assist")
    st.caption("Respuestas sobre la documentación interna de Nubbix (RR. HH., Finanzas e IT), con sus fuentes. "
               "La pregunta no se guarda.")
    with st.form("consulta", clear_on_submit=False):
        pregunta = st.text_area("Tu pregunta", max_chars=config.MAX_QUESTION_CHARS, height=100)
        enviar = st.form_submit_button("Preguntar", type="primary")
    if enviar:
        if not pregunta.strip():
            st.warning("Escribí una pregunta.")
            return
        with st.spinner("Buscando en la documentación…"):
            st.session_state["resultado"] = consultar(pregunta)
    if "resultado" in st.session_state:
        mostrar(st.session_state["resultado"])


main()
