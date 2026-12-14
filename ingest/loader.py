"""Carga del corpus: cada documento con su hash y sus secciones `##` (L2).

El corpus de Nubbix es Markdown con un título `#` por documento y secciones `##`. Cada sección
guarda su posición (offsets en caracteres) dentro del texto del documento: la estrategia `fijo`
la usa para saber qué secciones toca cada ventana.

Si un documento no tiene esa forma (sin `#`, o sin ninguna `##`), la carga falla con un error
claro: es mejor frenar la ingesta que indexar un documento mal partido sin enterarse.
"""

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

from src import config

_H1 = re.compile(r"^# (.+)$", re.MULTILINE)
_H2 = re.compile(r"^## (.+)$", re.MULTILINE)


@dataclass(frozen=True)
class Seccion:
    indice: int        # Posición de la sección en el documento (0, 1, 2...)
    titulo: str        # Título del `##`, sin los numerales: "Licencias y Vacaciones"
    cuerpo: str        # Texto de la sección SIN la línea del título
    inicio: int        # Offset (carácter) donde empieza la línea `## ...` en Documento.texto
    fin: int           # Offset donde termina la sección (sin el espacio en blanco final)


@dataclass(frozen=True)
class Documento:
    source: str                    # Nombre del archivo: "hr_policies.md" (se usa para citar)
    titulo: str                    # Título del `#`: "Políticas de Recursos Humanos - Nubbix"
    texto: str                     # Contenido completo, tal como está en el archivo
    hash: str                      # Huella del contenido (L2): si el texto no cambia, el hash tampoco
    secciones: tuple[Seccion, ...]


def hash_documento(texto: str) -> str:
    """SHA-256 del texto (12 caracteres, como en L2, "Identificadores deterministas")."""
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()[:12]


def parsear(source: str, texto: str) -> Documento:
    """Separa un documento Markdown en título y secciones `##`."""
    h1 = _H1.search(texto)
    if h1 is None:
        raise ValueError(f"{source}: no tiene título '# ...'.")
    encabezados = list(_H2.finditer(texto))
    if not encabezados:
        raise ValueError(f"{source}: no tiene ninguna sección '## ...'.")

    secciones = []
    for i, h2 in enumerate(encabezados):
        inicio = h2.start()
        # La sección termina donde empieza la siguiente `##` (o al final del documento),
        # sin contar las líneas en blanco que las separan.
        limite = encabezados[i + 1].start() if i + 1 < len(encabezados) else len(texto)
        fin = inicio + len(texto[inicio:limite].rstrip())
        cuerpo = texto[h2.end():fin].strip()
        if not cuerpo:
            raise ValueError(f"{source}: la sección '{h2.group(1).strip()}' está vacía.")
        secciones.append(Seccion(indice=i, titulo=h2.group(1).strip(), cuerpo=cuerpo, inicio=inicio, fin=fin))

    return Documento(
        source=source,
        titulo=h1.group(1).strip(),
        texto=texto,
        hash=hash_documento(texto),
        secciones=tuple(secciones),
    )


def cargar_corpus(directorio: Path = config.CORPUS_DIR) -> list[Documento]:
    """Lee todos los .md del directorio, en orden alfabético (orden estable = IDs estables)."""
    archivos = sorted(directorio.glob("*.md"))
    if not archivos:
        raise FileNotFoundError(f"No hay documentos .md en {directorio}.")
    # read_text con universal newlines: un CRLF se lee como \n, así que el texto (y su hash) es el
    # mismo en cualquier sistema. El .gitattributes con eol=lf además deja los archivos idénticos
    # byte a byte, para poder verificar con sha256sum que el corpus no se modificó.
    return [parsear(archivo.name, archivo.read_text(encoding="utf-8")) for archivo in archivos]
