"""Búsqueda léxica BM25, propia y en memoria (L3 › Búsqueda híbrida › BM25).

Se arma sobre los mismos chunks que la colección vectorial de la estrategia (vector_store.todos).
Con 18 a 30 chunks se construye en milisegundos, así que no se persiste.

Fórmula de L3, para un término t y un chunk d:

    IDF(t)      = ln(1 + (N − df(t) + 0,5) / (df(t) + 0,5))
    score(t, d) = IDF(t) · tf · (k1 + 1) / (tf + k1 · (1 − b + b · |d| / largo_promedio))

|d| es el largo del chunk en términos BM25 (misma tokenización que tf), no en tokens de Voyage.
"""

import math
import re
import unicodedata
from collections import Counter

K1 = 1.5    # Saturación de la frecuencia (L3)
B = 0.75    # Normalización por largo (L3)

# Stopwords del español: artículos, preposiciones, pronombres, conjunciones y verbos auxiliares
# frecuentes. Sin stemming (limitación documentada en docs/decisiones.md).
STOPWORDS = frozenset("""
a al algo algun alguna algunas alguno algunos ante antes aquel aquella aquellas aquellos aqui
asi aun bajo cada como con contra cual cuales cualquier cuando cuanto de del desde donde dos
durante e el ella ellas ello ellos en entre era eran es esa esas ese eso esos esta estaba estan
estar estas este esto estos fue fueron ha haber habia han has hasta hay la las le les lo los mas
me mi mis mucho muy nada ni no nos nosotros o os otra otras otro otros para pero poco por porque
puede pueden que quien quienes se sea sean segun ser si sin sobre son su sus tambien tan tanto
te tiene tienen todo todos tu tus un una unas uno unos usted ustedes y ya yo
""".split())

_NO_ALFANUMERICO = re.compile(r"[^0-9a-z]+")


def _sin_tildes(texto: str) -> str:
    """Quita tildes y diéresis: NFD separa la letra de su marca y se descartan las marcas."""
    return "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn")


def tokenizar(texto: str) -> list[str]:
    """Minúsculas, sin tildes, partido en todo lo que no sea letra o dígito y sin stopwords.

    "¿Qué pasa con #it-ops y USD 2000?" → ["pasa", "it", "ops", "usd", "2000"]
    """
    terminos = _NO_ALFANUMERICO.split(_sin_tildes(texto.lower()))
    return [t for t in terminos if t and t not in STOPWORDS]


class BM25:
    """Índice BM25 sobre una lista de (id, texto)."""

    def __init__(self, documentos: list[tuple[str, str]], k1: float = K1, b: float = B):
        if not documentos:
            raise ValueError("BM25 necesita al menos un documento.")
        self.k1, self.b = k1, b
        self.ids = [i for i, _ in documentos]
        self.frecuencias = [Counter(tokenizar(texto)) for _, texto in documentos]
        self.largos = [sum(f.values()) for f in self.frecuencias]
        self.largo_promedio = sum(self.largos) / len(self.largos)
        n = len(documentos)
        df = Counter(t for f in self.frecuencias for t in f)
        self.idf = {t: math.log(1 + (n - d + 0.5) / (d + 0.5)) for t, d in df.items()}

    def puntaje(self, terminos: list[str], indice: int) -> float:
        """Suma de score(t, d) sobre los términos de la consulta (con repeticiones, como en L3)."""
        tf_doc = self.frecuencias[indice]
        norma = self.k1 * (1 - self.b + self.b * self.largos[indice] / self.largo_promedio)
        total = 0.0
        for t in terminos:
            tf = tf_doc.get(t, 0)
            if tf:
                total += self.idf[t] * tf * (self.k1 + 1) / (tf + norma)
        return total

    def buscar(self, consulta: str, n: int) -> list[tuple[str, float]]:
        """Los `n` chunks con puntaje > 0, del mayor al menor. Empates: por id, para que sea determinista."""
        terminos = tokenizar(consulta)
        puntajes = [(self.ids[i], self.puntaje(terminos, i)) for i in range(len(self.ids))]
        con_puntaje = [p for p in puntajes if p[1] > 0]
        con_puntaje.sort(key=lambda p: (-p[1], p[0]))
        return con_puntaje[:n]


def fusion_rrf(rankings: list[list[str]], k: int) -> list[tuple[str, float]]:
    """Reciprocal Rank Fusion (L3 › Combinar dos rankings): cada ranking suma 1 / (k + posición).

    `rankings`: listas de ids, del más al menos relevante. Ignora los puntajes de origen porque
    coseno y BM25 viven en escalas distintas. Empates: por id, para que sea determinista.
    """
    puntajes: dict[str, float] = {}
    for ranking in rankings:
        for posicion, id_ in enumerate(ranking, 1):
            puntajes[id_] = puntajes.get(id_, 0.0) + 1 / (k + posicion)
    return sorted(puntajes.items(), key=lambda x: (-x[1], x[0]))
