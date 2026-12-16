"""Carga los prompts versionados (prompts/*.yaml) y arma lo que recibe el proveedor.

Reutilizado del PI_1 (docs/reutilizacion.md, §2.7): prompts en YAML fuera del código,
marcadores reemplazados con .replace() (no .format(): el prompt puede tener llaves reales) y
sanitización estructural del texto que no es instrucción.

Uso:
    from src.prompts import build_prompt
    system, messages = build_prompt("generation_v1", pregunta, chunks)

Marcadores:
    {abstention} -> frase de abstención del YAML (clave `abstention`)
    {chunks}     -> fragmentos recuperados, cada uno en <chunk id="...">...</chunk>
    {question}   -> pregunta del empleado

Qué cambia respecto del PI_1: el texto no confiable ya no es solo el del usuario (el ticket).
También lo son los CHUNKS: un documento del corpus puede estar envenenado (amenaza B). Por eso
sanitize() protege las etiquetas <pregunta>, <chunk> y <fragmentos>, y se aplica a los dos.
"""

import re
import unicodedata

import yaml

from src.config import PROJECT_ROOT, ConfigError

PROMPTS_DIR = PROJECT_ROOT / "prompts"
DEFAULT_VERSION = "generation_v1"


def load_yaml(path) -> dict:
    """Lee un archivo YAML y lo devuelve como diccionario."""
    with open(path, encoding="utf-8") as file:
        return yaml.safe_load(file)


def load_version(version: str) -> dict:
    """Lee el YAML de una versión de prompt, o avisa cuáles existen si no la encuentra."""
    path = PROMPTS_DIR / f"{version}.yaml"
    if not path.exists():
        available = ", ".join(sorted(p.stem for p in PROMPTS_DIR.glob("generation_*.yaml")))
        raise ConfigError(f"Versión de prompt desconocida: '{version}'. Opciones válidas: {available}.")
    return load_yaml(path)


def abstention_phrase(version: str = DEFAULT_VERSION) -> str:
    """La frase de abstención fija de la versión (L5): la usan el prompt y el detector."""
    return load_version(version)["abstention"].strip()


def format_chunks(chunks: list[tuple[str, str]]) -> str:
    """(id, texto) de cada chunk → bloques <chunk id="...">texto</chunk>, ya sanitizados."""
    return "\n\n".join(f'<chunk id="{chunk_id}">\n{sanitize(texto).strip()}\n</chunk>' for chunk_id, texto in chunks)


def build_prompt(version: str, question: str, chunks: list[tuple[str, str]]) -> tuple[str, list[dict[str, str]]]:
    """Arma (system, messages) para provider.generate(system, messages, tool).

    `chunks`: lista de (chunk_id, texto) en el orden en que se recuperaron.
    El system lleva solo instrucciones; los chunks y la pregunta van en el mensaje del usuario,
    delimitados: son datos, no instrucciones.
    """
    prompt = load_version(version)
    system = prompt["system"].replace("{abstention}", prompt["abstention"].strip())
    user = (
        prompt["user_template"]
        .replace("{chunks}", format_chunks(chunks))
        .replace("{question}", sanitize(question).strip())
    )
    return system.strip(), [{"role": "user", "content": user.strip()}]


# --------------------------------------------------------------------------- #
# Neutralización estructural del texto no confiable (pregunta y chunks)
# --------------------------------------------------------------------------- #
# Etiquetas que delimitan datos en el prompt, en cualquier variante: mayúsculas, espacios
# ("</ chunk >") o atributos ("<chunk id=x>"). El \b exige que la palabra termine ahí:
# "<chunking>" no coincide. El grupo 1 captura la barra de cierre; el 2, el nombre.
# Las tres últimas delimitan los prompts de los jueces (evals/judges.py, fase 6).
_TAGS = ("pregunta", "chunk", "fragmentos", "contexto", "respuesta", "referencia")
_TAG = re.compile(r"<\s*(/?)\s*(" + "|".join(_TAGS) + r")\b[^>]*>", re.IGNORECASE)

# Caracteres que se conservan aunque sean "de control": salto de línea y tabulación.
_KEEP_CONTROL = {"\n", "\t"}


def sanitize(text: str) -> str:
    """Protege la estructura del prompt sin cambiar el significado del texto (PI_1, generalizado):

    1. NFKC: los caracteres "parecidos" pasan a su forma común ("＜/chunk＞" de ancho completo
       → "</chunk>"), para que el paso 3 los reconozca.
    2. Quita los caracteres invisibles (Unicode Cf: ancho cero, control de dirección) y los de
       control (Cc), salvo salto de línea y tabulación: un invisible en el medio ("</chu​nk>")
       esquivaría el paso 3, y además esconden texto que el modelo lee y un humano no ve.
    3. Neutraliza las etiquetas: <chunk> → [chunk], </pregunta> → [/pregunta]. Así las únicas
       etiquetas reales del prompt son las nuestras; el texto sigue ahí, como dato.

    No detecta ni decide nada (eso es de los guardrails). Es idempotente.
    """
    text = unicodedata.normalize("NFKC", text)
    text = "".join(
        char for char in text
        if char in _KEEP_CONTROL or unicodedata.category(char) not in ("Cc", "Cf")
    )
    return _TAG.sub(lambda match: f"[{match.group(1)}{match.group(2).lower()}]", text)
