"""Exact word count for the user's own messages and IAchat's answers.

A language model cannot reliably count words, and it should never tell the user
it lacks a tool: IAchat counts locally and gives it the exact number.
"""
from __future__ import annotations

import re

_COUNT_MARKERS = (
    re.compile(r"(?i)\bcu[aá]nt[ao]s?\s+palabras\b"),
    re.compile(r"(?i)\bn[uú]mero\s+de\s+palabras\b"),
    re.compile(
        r"(?i)\b(?:cont[aá](?:me)?|contar|calcul[aá](?:me)?)\s+"
        r"(?:el\s+)?(?:n[uú]mero\s+de\s+|cu[aá]nt[ao]s?\s+)?(?:las\s+)?palabras\b"
    ),
)
# A request that also changes the text needs the model; only a pure question
# gets a direct local answer.
_EDIT_VERBS = re.compile(
    r"(?i)\b(?:acort\w*|reduc\w*|ampli\w*|alarg\w*|reescrib\w*|correg\w*|"
    r"edit\w*|resum\w*|agreg\w*|a[ñn]ad\w*|quit\w*|sac\w*|cambi\w*|continu\w*|"
    r"mejor\w*|tradu\w*|gener\w*|escrib\w*|redact\w*)\b"
)
_USER_OWN = re.compile(
    r"(?i)\bmi(?:s)?\s+(?:mensaje|texto|consulta|pregunta|pedido)\b"
)


def is_word_count_question(text: str) -> bool:
    """True when the user asks how many words a text has."""
    if not isinstance(text, str):
        return False
    return any(marker.search(text) for marker in _COUNT_MARKERS)


def count_words(text: str) -> int:
    return len((text or "").split())


def target_text(history, text: str) -> str:
    """The previous text a follow-up question refers to (answer or user message)."""
    return _target(history, text)[1]


def _target(history, text: str) -> tuple[str, str]:
    """The previous text the question refers to: the answer or the user's message."""
    role = "user" if _USER_OWN.search(text or "") else "assistant"
    for turn in reversed(history or []):
        if turn.get("role") == role and isinstance(turn.get("content"), str) and turn["content"].strip():
            return role, turn["content"]
    return role, ""


def local_answer(history, text: str) -> str | None:
    """Exact answer for a pure word-count question, or None if the model is needed."""
    if not is_word_count_question(text) or _EDIT_VERBS.search(text or ""):
        return None
    role, target = _target(history, text)
    if not target:
        return None
    words = count_words(target)
    if role == "user":
        return f"Tu mensaje anterior tiene exactamente {words} palabras."
    return f"Mi respuesta anterior tiene exactamente {words} palabras."


def count_note(history, text: str) -> str:
    """System note with the exact count, for questions mixed with other tasks."""
    if not is_word_count_question(text):
        return ""
    role, target = _target(history, text)
    if not target:
        return ""
    words = count_words(target)
    which = "tu mensaje anterior" if role == "user" else "la respuesta anterior de IAchat"
    return (
        f"[CONTEO EXACTO CALCULADO POR IACHAT] {which} tiene exactamente "
        f"{words} palabras (contadas separando por espacios). Usá ese número "
        f"tal cual. Nunca digas que no tenés una herramienta para contar palabras."
    )
