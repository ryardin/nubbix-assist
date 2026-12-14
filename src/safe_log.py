"""Texto en los logs sin exponer datos (amenaza D: logs leídos por otros empleados).

Reutilizado del PI_1 sin cambios de lógica (docs/reutilizacion.md, §2.11); solo cambia el
nombre ticket_hash → question_hash.

Dos funciones que usan el pipeline y las métricas:
- question_hash(text): huella del texto con HMAC-SHA256 y sal secreta. Sirve para reconocer
  una pregunta repetida sin guardarla. Con sal, quien tenga el log no puede calcular el hash
  de preguntas probables ("¿cuántos días de licencia por depresión...?") y compararlos.
- loggable(text): lo que se escribe en un log cuando hay que mencionar un texto. El texto
  crudo solo se muestra si config.LOG_RAW_TEXT lo permite (fuera de producción y a propósito).
"""

import hashlib
import hmac

from src import config


def question_hash(text: str) -> str:
    """HMAC-SHA256 del texto con la sal GUARD_HASH_SALT, en hexadecimal (64 caracteres)."""
    return hmac.new(config.get_hash_salt(), text.encode("utf-8"), hashlib.sha256).hexdigest()


def loggable(text: str) -> str:
    """Texto crudo solo si el entorno lo permite; si no, un resumen que no lo revela."""
    if config.LOG_RAW_TEXT:
        return text
    return f"<{len(text)} car., hash {question_hash(text)[:8]}>"
