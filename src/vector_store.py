"""Interfaz propia sobre Chroma (L3): crear, escribir, buscar, leer todo e info.

El resto del sistema no importa chromadb: usa estas funciones. Es la misma idea que el cliente
LLM y que src/embeddings.py (L1): si mañana el índice pasa a pgvector, cambia este archivo.

Decisiones (L3, "Chroma local" y "Lo que la base no sabe"):
- Una colección por configuración de chunking: "nubbix_fijo_100_25", "nubbix_seccion_350".
  Nunca se mezclan chunks de configuraciones distintas (L2).
- space="cosine": Chroma usa L2 por defecto, y el número que devuelve no sería el coseno.
- embedding_function=None: los vectores los pone el sistema; si no, Chroma embeddearía con un
  modelo propio, de otro espacio.
- En los metadatos de la colección se guardan el modelo, la dimensión y la estrategia. Al abrirla
  para consultar, se verifica que coincidan con config: la base guarda números y "no sabe" con
  qué modelo se generaron.
- Telemetría anónima de Chroma apagada: el índice tiene documentación interna (amenaza interna
  y datos de la empresa: que la librería no mande nada afuera).
"""

from dataclasses import dataclass

import chromadb
from chromadb.config import Settings

from src import config


class IndiceError(Exception):
    """El índice no existe o no es compatible con la configuración actual."""


@dataclass
class Resultado:
    """Un chunk recuperado. `similitud` es el puntaje del modo de búsqueda (src/retriever.py)."""

    id: str
    texto: str
    metadatos: dict
    similitud: float     # vector: coseno (1 - distancia); bm25/hybrid: su puntaje. ORDENA, no es probabilidad (L1)


def nombre_coleccion(strategy_id: str) -> str:
    """'fijo-100-25' → 'nubbix_fijo_100_25' (Chroma no admite algunos caracteres en nombres)."""
    return "nubbix_" + strategy_id.replace("-", "_")


_cliente = None


def _get_cliente():
    global _cliente
    if _cliente is None:
        _cliente = chromadb.PersistentClient(
            path=str(config.CHROMA_DIR),
            settings=Settings(anonymized_telemetry=False),
        )
    return _cliente


def _metadatos_indice(strategy_id: str) -> dict:
    return {
        "embedding_provider": config.EMBEDDING["provider"],
        "embedding_model": config.EMBEDDING["model"],
        "embedding_dimension": config.EMBEDDING["dimension"],
        "strategy_id": strategy_id,
    }


def recrear(strategy_id: str):
    """Borra la colección de esa configuración (si existe) y la crea vacía.

    La ingesta corre de cero: así el índice nunca queda mezclado con una versión anterior
    (L2, "Borrar es parte de actualizar" y "Cuándo sí hay que re-indexar todo").
    """
    cliente = _get_cliente()
    nombre = nombre_coleccion(strategy_id)
    if nombre in [c.name for c in cliente.list_collections()]:
        cliente.delete_collection(nombre)
    return cliente.create_collection(
        nombre,
        configuration={"hnsw": {"space": "cosine"}},
        embedding_function=None,
        metadata=_metadatos_indice(strategy_id),
    )


def abrir(strategy_id: str):
    """Abre la colección para consultar, verificando que sea compatible con config."""
    cliente = _get_cliente()
    nombre = nombre_coleccion(strategy_id)
    if nombre not in [c.name for c in cliente.list_collections()]:
        raise IndiceError(
            f"No existe el índice '{nombre}'. Construilo con: "
            f"python -m ingest.ingest --strategy {strategy_id.split('-')[0]}"
        )
    coleccion = cliente.get_collection(nombre, embedding_function=None)
    esperado, guardado = _metadatos_indice(strategy_id), coleccion.metadata or {}
    distintos = {k: (guardado.get(k), v) for k, v in esperado.items() if guardado.get(k) != v}
    if distintos:
        detalle = ", ".join(f"{k}: índice={g!r} config={c!r}" for k, (g, c) in distintos.items())
        raise IndiceError(
            f"El índice '{nombre}' se construyó con otra configuración ({detalle}). "
            f"Consultarlo mezclaría vectores de espacios distintos: volvé a correr la ingesta."
        )
    return coleccion


def escribir(coleccion, ids: list[str], vectores: list[list[float]], textos: list[str], metadatos: list[dict]) -> None:
    """upsert: inserta, o reemplaza si el id ya existe (L3)."""
    coleccion.upsert(ids=ids, embeddings=vectores, documents=textos, metadatas=metadatos)


def buscar(coleccion, vector: list[float], n: int) -> list[Resultado]:
    """Los n chunks más parecidos al vector, del más al menos parecido."""
    r = coleccion.query(query_embeddings=[vector], n_results=n, include=["documents", "metadatas", "distances"])
    # La respuesta trae una lista por cada consulta enviada: se toma la [0] (L3).
    # Chroma devuelve DISTANCIA coseno (menor = más parecido): similitud = 1 - distancia.
    return [
        Resultado(id=i, texto=t, metadatos=m, similitud=round(1 - d, 6))
        for i, t, m, d in zip(r["ids"][0], r["documents"][0], r["metadatas"][0], r["distances"][0])
    ]


def todos(coleccion) -> list[Resultado]:
    """Todos los chunks de la colección (para armar BM25 en memoria, fase 3). Sin similitud."""
    r = coleccion.get(include=["documents", "metadatas"])
    return [Resultado(id=i, texto=t, metadatos=m, similitud=0.0) for i, t, m in zip(r["ids"], r["documents"], r["metadatas"])]


def info(coleccion) -> dict:
    """Nombre, cantidad de chunks y metadatos del índice."""
    return {"coleccion": coleccion.name, "chunks": coleccion.count(), **(coleccion.metadata or {})}
