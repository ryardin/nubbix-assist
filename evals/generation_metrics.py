"""Chequeos deterministas de la generación y diagnóstico por pregunta (L5, sin LLM).

    hechos_clave(respuesta, hechos)        → (presentes, total)
    citas_pertinentes(citados, esperados)  → fracción de citados que están en la evidencia
    diagnostico(recall, faithfulness, correctitud) → dónde está la falla (L5 › Diagnosticar)
"""

import re
import unicodedata

# Separador de miles entre dígitos: "45,000" y "45.000" → "45000". No toca decimales ("2,5").
_MILES = re.compile(r"(?<=\d)[.,](?=\d{3}(?!\d))")


def normalizar(texto: str) -> str:
    """Minúsculas, sin tildes, sin separadores de miles, "100 %" = "100%" y espacios simples."""
    texto = unicodedata.normalize("NFKD", texto.lower())
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    texto = _MILES.sub("", texto)
    texto = re.sub(r"(\d)\s+%", r"\1%", texto)
    return " ".join(texto.split())


def contiene(respuesta: str, hecho: str) -> bool:
    """El hecho aparece como término completo: "16" no coincide dentro de "2016"."""
    patron = r"(?<!\w)" + re.escape(normalizar(hecho)) + r"(?!\w)"
    return re.search(patron, normalizar(respuesta)) is not None


def hechos_clave(respuesta: str, hechos: list[str]) -> tuple[int, int]:
    return sum(contiene(respuesta, h) for h in hechos), len(hechos)


def citas_pertinentes(citados: list[str], esperados: list[str]) -> float | None:
    """Citados que cubren evidencia / citados. None si no citó nada (abstención)."""
    if not citados:
        return None
    return sum(c in esperados for c in citados) / len(citados)


def diagnostico(recall: float | None, faithfulness: float | None, correctitud: float | None) -> str:
    """Tabla de L5 › Diagnosticar, para una pregunta con respuesta.

    | Recall | Faithfulness | Correctitud | Dónde está el problema
    | Bajo   | —            | Baja        | Retrieval
    | Alto   | Baja         | —           | Generación (agrega datos que no están en el contexto)
    | Alto   | Alta         | Baja        | Generación (interpretó mal) o golden (revisar la etiqueta)
    | Alto   | Alta         | Alta        | Funciona

    "Alto" = 1 (toda la evidencia llegó; con 1 a 3 piezas no hay término medio útil). Una
    abstención indebida tiene faithfulness None: no agregó nada, así que no es "baja".
    """
    if correctitud is None:
        return "sin_veredicto"
    fiel = faithfulness is None or faithfulness == 1
    if recall < 1 and correctitud < 1:
        return "retrieval"
    if not fiel:
        return "generacion_agrega"
    if correctitud < 1:
        return "generacion_o_etiqueta"
    return "funciona"
