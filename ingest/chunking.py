"""Las dos estrategias de chunking (L2), bien distintas entre sí:

- A · `fijo`: ventana deslizante de N tokens con overlap, sobre el texto completo de cada
  documento. Corta donde cae, como en L2; es la línea de base.
- B · `seccion`: un chunk por sección `##`, con la ruta de headers antepuesta
  ("Documento > Sección"). Una sección que supera el tope se parte por bloques enteros.

Las dos miden en tokens del modelo de embeddings (src.embeddings) y devuelven Chunk con:
- un id DETERMINISTA, `{source}::{estrategia}::{nn}` (L2: nunca uuid4);
- metadatos planos (Chroma no acepta diccionarios anidados, L3), cada uno con un uso:

| Campo        | Uso                                                              |
|--------------|------------------------------------------------------------------|
| source       | Citar (archivo de origen)                                        |
| titulo_doc   | Citar (ruta de headers)                                          |
| section      | Citar y diagnosticar. En `fijo`: la sección donde empieza        |
| sections     | Todas las secciones que toca el chunk (en `seccion`, una sola)   |
| strategy     | "fijo" | "seccion": no mezclar configuraciones (L2)              |
| strategy_id  | Estrategia + parámetros: "fijo-100-25" | "seccion-350"            |
| part         | "1/1": si una sección se subdividió (solo `seccion`)             |
| hash_doc     | Detectar cambios del corpus (L2, actualización incremental)      |
| n_tokens     | Costo de contexto al comparar estrategias                         |
| char_start/end | Solo `fijo`: posición en el documento, para el diagnóstico      |
"""

import re
from dataclasses import dataclass

from ingest.loader import Documento
from src import embeddings


@dataclass(frozen=True)
class Chunk:
    id: str
    texto: str          # Lo que se embeddea y lo que recibe el LLM
    metadatos: dict


def id_fijo(tamanio: int, overlap: int) -> str:
    return f"fijo-{tamanio}-{overlap}"


def id_seccion(max_tokens: int) -> str:
    return f"seccion-{max_tokens}"


def _chunk_id(source: str, strategy_id: str, n: int) -> str:
    return f"{source}::{strategy_id}::{n:02d}"


# --------------------------------------------------------------------------- #
# A · fijo: ventana deslizante (L2, "Estrategia 2")
# --------------------------------------------------------------------------- #
def chunk_fijo(doc: Documento, tamanio: int, overlap: int) -> list[Chunk]:
    """Ventanas de `tamanio` tokens; cada una empieza `tamanio - overlap` tokens después.

    Igual que en L2: trabaja sobre tokens pero corta el texto ORIGINAL con los offsets en
    caracteres, para no romper tildes al decodificar tokens sueltos.
    """
    if not 0 <= overlap < tamanio:
        raise ValueError("overlap tiene que ser >= 0 y menor que tamanio")
    offsets = embeddings.tokenizar(doc.texto)
    strategy_id = id_fijo(tamanio, overlap)
    paso = tamanio - overlap
    chunks = []

    for n, inicio in enumerate(range(0, len(offsets), paso)):
        fin = min(inicio + tamanio, len(offsets))
        desde = offsets[inicio][0]
        hasta = offsets[fin][0] if fin < len(offsets) else len(doc.texto)
        texto = doc.texto[desde:hasta]
        # Secciones que toca la ventana: las que se superponen con [desde, hasta).
        tocadas = [s.titulo for s in doc.secciones if s.inicio < hasta and desde < s.fin]
        chunks.append(Chunk(
            id=_chunk_id(doc.source, strategy_id, n),
            texto=texto,
            metadatos={
                "source": doc.source,
                "titulo_doc": doc.titulo,
                # La primera ventana empieza en el título `#`, antes de toda sección: se le asigna
                # la primera sección que toca.
                "section": tocadas[0] if tocadas else "",
                "sections": tocadas,
                "strategy": "fijo",
                "strategy_id": strategy_id,
                "hash_doc": doc.hash,
                "n_tokens": fin - inicio,
                "char_start": desde,
                "char_end": hasta,
            },
        ))
        if fin == len(offsets):      # la última ventana ya llegó al final
            break
    return chunks


# --------------------------------------------------------------------------- #
# B · seccion: por estructura, con ruta de headers (L2, "Chunking por estructura")
# --------------------------------------------------------------------------- #
def partir_por_bloques(texto: str, max_tokens: int) -> list[str]:
    """Agrupa bloques enteros (párrafo, tabla, lista) sin pasar `max_tokens` (L2).

    Un bloque nunca se corta por dentro: si un bloque solo supera el máximo, queda como un
    chunk más grande que el resto.
    """
    bloques = [b.strip() for b in re.split(r"\n\s*\n", texto) if b.strip()]
    partes, actual = [], []
    for bloque in bloques:
        if actual and embeddings.contar_tokens("\n\n".join(actual + [bloque])) > max_tokens:
            partes.append("\n\n".join(actual))
            actual = []
        actual.append(bloque)
    if actual:
        partes.append("\n\n".join(actual))
    return partes


def chunk_por_seccion(doc: Documento, max_tokens: int) -> list[Chunk]:
    """Un chunk por sección, con la ruta "Documento > Sección" antepuesta."""
    strategy_id = id_seccion(max_tokens)
    chunks = []
    n = 0
    for seccion in doc.secciones:
        if embeddings.contar_tokens(seccion.cuerpo) <= max_tokens:
            partes = [seccion.cuerpo]
        else:
            partes = partir_por_bloques(seccion.cuerpo, max_tokens)
        ruta = f"{doc.titulo} > {seccion.titulo}"
        for i, parte in enumerate(partes, start=1):
            # La ruta se embeddea junto con el texto: el vector "sabe" de qué documento y sección
            # viene, aunque el cuerpo no lo diga (L2, "La ruta de headers").
            texto = f"{ruta}\n\n{parte}"
            chunks.append(Chunk(
                # El id lleva "seccion" sin el tope (como en el contrato de ESTRUCTURA.md): el tope
                # solo cambia algo si una sección lo supera, y queda registrado en strategy_id.
                id=_chunk_id(doc.source, "seccion", n),
                texto=texto,
                metadatos={
                    "source": doc.source,
                    "titulo_doc": doc.titulo,
                    "section": seccion.titulo,
                    "sections": [seccion.titulo],
                    "strategy": "seccion",
                    "strategy_id": strategy_id,
                    "part": f"{i}/{len(partes)}",
                    "hash_doc": doc.hash,
                    "n_tokens": embeddings.contar_tokens(texto),
                },
            ))
            n += 1
    return chunks


# --------------------------------------------------------------------------- #
# Punto de entrada común
# --------------------------------------------------------------------------- #
ESTRATEGIAS = ("fijo", "seccion")


def chunkear(docs: list[Documento], estrategia: str, *, tamanio: int, overlap: int, max_tokens: int) -> list[Chunk]:
    """Aplica la estrategia a todos los documentos. Los parámetros vienen de config (o de la CLI)."""
    if estrategia == "fijo":
        return [c for doc in docs for c in chunk_fijo(doc, tamanio, overlap)]
    if estrategia == "seccion":
        return [c for doc in docs for c in chunk_por_seccion(doc, max_tokens)]
    raise ValueError(f"Estrategia desconocida: '{estrategia}'. Opciones: {', '.join(ESTRATEGIAS)}.")


def strategy_id(estrategia: str, *, tamanio: int, overlap: int, max_tokens: int) -> str:
    """Nombre de la configuración, para la colección de Chroma y los IDs."""
    return id_fijo(tamanio, overlap) if estrategia == "fijo" else id_seccion(max_tokens)
