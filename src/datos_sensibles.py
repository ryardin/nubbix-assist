"""Datos sensibles en la consulta (amenaza C): se enmascaran ANTES de que salgan del proceso.

El paquete de guardrails clasifica primero y enmascara después: en el PI_1 alcanzaba, pero acá
una contraseña pegada en la pregunta llegaría a los moderadores (Anthropic, Groq, OpenAI).
Por eso el pipeline llama a enmascarar_entrada() antes de check_input, y ni los moderadores,
ni Voyage, ni el generador reciben el dato original. No se tocó el paquete.

En la salida hace falta lo contrario: it@nubbix.com está publicado en el manual de IT y el
empleado lo necesita. enmascarar_salida() conserva los datos que figuran en los chunks citados.
"""

import re

from src.guardrails.decision import FLAG, Reason, most_severe
from src.guardrails.normalize import fold, normalize
from src.guardrails.pii import EMAIL, PHONE, mask_pii

CREDENCIAL = "credencial"
AVISO_CREDENCIAL = ("Aviso: tu consulta parecía incluir una contraseña o un token. No compartas credenciales "
                    "por ningún canal y cambia la que escribiste.")

_NOMBRE = r"\b(?:contrasenas?|claves?|password|passwd|pass|token|api[ _-]?key|secret|pin)\b"
# Sobre la copia sin tildes y en minúsculas (fold conserva las posiciones):
# - "contraseña: X" o "token=X": se toma cualquier valor de 4 caracteres o más;
# - "mi contraseña de Google es X": el valor tiene que traer un dígito o un símbolo. Así
#   "la contraseña es obligatoria" no se confunde con una credencial.
_POR_CONTEXTO = [
    re.compile(_NOMBRE + r"(?:\s+[a-z]+){0,6}\s*[:=]\s*[\"']?(?P<valor>[^\s\"']{4,})"),
    re.compile(_NOMBRE + r"(?:\s+[a-z]+){0,6}?\s+(?:es|era|is)\s+[\"']?"
               r"(?P<valor>(?=[^\s\"']*[\d!@#$%&*_+])[^\s\"']{4,})"),
]
# Formatos de claves conocidos: no necesitan contexto.
_POR_FORMATO = re.compile(
    r"\b(?:sk-[\w-]{16,}|gsk_\w{16,}|AIza[\w-]{20,}|gh[pousr]_\w{20,}|AKIA[A-Z0-9]{16}"
    r"|xox[abprs]-[\w-]{10,}|eyJ[\w-]{10,}\.[\w-]{10,}\.[\w-]+)"
)


def enmascarar_entrada(texto: str) -> tuple[str, list[str]]:
    """(texto sin credenciales ni PII, tipos encontrados). El texto sale normalizado."""
    texto = normalize(texto)
    texto, cantidad = _POR_FORMATO.subn("[credencial]", texto)
    for patron in _POR_CONTEXTO:
        # De atrás hacia adelante: cada reemplazo cambia el largo.
        for m in reversed(list(patron.finditer(fold(texto)))):
            inicio, fin = m.span("valor")
            if texto[inicio:fin].startswith("[credencial"):
                continue
            texto = texto[:inicio] + "[credencial]" + texto[fin:]
            cantidad += 1
    texto, tipos = mask_pii(texto)
    return texto, ([CREDENCIAL] if cantidad else []) + tipos


def anotar(decision, tipos: list[str]) -> None:
    """Suma a la decisión de entrada la credencial que se enmascaró antes (solo el código)."""
    if CREDENCIAL in tipos:
        decision.reasons.append(Reason("credencial_en_pregunta", "rule", "datos_sensibles", 1.0, FLAG))
        decision.action = most_severe([decision.action, FLAG])


def enmascarar_salida(respuesta: str, textos_citados: list[str]) -> str:
    """Enmascara la PII de la respuesta, salvo la que está escrita igual en un chunk citado."""
    publicados = {m.group(0) for texto in textos_citados for patron in (EMAIL, PHONE)
                  for m in patron.finditer(texto)}
    texto, guardados = normalize(respuesta), []

    def apartar(m: re.Match) -> str:
        if m.group(0) not in publicados:
            return m.group(0)
        guardados.append(m.group(0))
        return f"{chr(0xE001 + len(guardados) - 1)}"   # marca temporal (Unicode de uso privado)

    for patron in (EMAIL, PHONE):
        texto = patron.sub(apartar, texto)
    texto, _ = mask_pii(texto)
    for i, valor in enumerate(guardados):
        texto = texto.replace(f"{chr(0xE001 + i)}", valor)
    return texto
