"""Control de calidad de las respuestas, independiente de la pregunta puntual.

El Router entrega una sola pasada y IAchat la mostraba tal cual, aunque no
contestara lo que se preguntó (una tabla de distancias donde se pedía la
duración, por ejemplo). Este módulo no arregla casos: describe familias de dato
(tiempo, distancia, precio, cantidad, fecha) que aparecen en la pregunta,
verifica que la respuesta entregue ese dato y, cuando falta, pide una única
reparación dirigida. La regla es general: la aplicación comprueba la respuesta
antes de mostrarla, en lugar de confiar en que el modelo la cumplió.
"""
from __future__ import annotations
import re
import unicodedata

# Cierres que prueban que la frase terminó y no hubo corte por presupuesto.
_TERMINALS = (".", "!", "?", "…", "»", '"', "'")

# Artefactos de plantilla de chat que algunos proveedores filtran en el texto.
# `<|start|>assistant` no es una respuesta: es el prefijo del turno del modelo.
_LEADING_TEMPLATE = re.compile(
    r"(?i)^(?:\s*<\|[a-z0-9_]+\|>\s*)+(?:assistant|user|system)?\s*[:>\-]?\s*"
)
_TEMPLATE_TOKENS = re.compile(r"(?i)<\|[a-z0-9_]+\|>|\[/?INST\]")


def strip_control_tokens(text: str) -> str:
    """Quita tokens de plantilla que un proveedor filtró en su texto.

    Una respuesta compuesta sólo por el prefijo de plantilla queda vacía, así
    el llamador puede reintentar en lugar de mostrar ``<|start|>assistant``
    como si fuera la contestación.
    """
    if not isinstance(text, str):
        return ""
    cleaned = _LEADING_TEMPLATE.sub("", text)
    return _TEMPLATE_TOKENS.sub("", cleaned).strip()

# (nombre del dato, lo que la pregunta pide, lo que la respuesta debe traer)
_FAMILIES = (
    (
        "duración",
        re.compile(
            r"(?i)\b(cu[aá]nt[oa]s?\s+(?:tarda|dura|demora)|duraci[oó]n|demora|"
            r"tiempo\s+de\s+viaje|cu[aá]nto\s+se\s+tarda|how\s+long|duration|"
            r"travel\s+time)\b"
        ),
        re.compile(
            r"(?i)(?:\d[\d.,]*\s*(?:h|hs|hrs?|horas?|min|minutos?|seg|segundos?|"
            r"d[ií]as?|semanas?|meses|años?)\b|"
            r"\b(?:una|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|once|doce|"
            r"quince|veinte)\s+(?:horas?|minutos?|d[ií]as?)\b)"
        ),
    ),
    (
        "distancia",
        re.compile(
            r"(?i)\b(distancia|cu[aá]nt[oa]s?\s+kil[oó]metros|kil[oó]metros|"
            r"kilometraje|how\s+far|distance)\b"
        ),
        re.compile(
            r"(?i)\b\d[\d.,]*\s*(?:km|kil[oó]metros|millas?)\b|\b(?:km|kil[oó]metros)\b"
        ),
    ),
    (
        "precio",
        re.compile(
            r"(?i)\b(cu[aá]nto\s+(?:sale|cuesta|costar[ií]a|saldr[ií]a|vale)|"
            r"precio|costo|tarifa|presupuesto|how\s+much|price|cost)\b"
        ),
        re.compile(
            r"(?:[$€]\s*\d|\b\d[\d.,]*\s*(?:pesos?|d[oó]lares?|euros?|ars|usd)\b|"
            r"\b(?:pesos?|d[oó]lares?|euros?)\b)",
            re.I,
        ),
    ),
    (
        "fecha u hora",
        re.compile(
            r"(?i)\b(cu[aá]ndo|a\s+qu[eé]\s+hora|qu[eé]\s+d[ií]a|fecha|"
            r"when|what\s+time|what\s+day)\b"
        ),
        re.compile(
            r"(?i)\b\d{1,2}(?::\d{2})?\s*(?:h|hs|am|pm)?\b|"
            r"\b(?:lunes|martes|mi[eé]rcoles|jueves|viernes|s[aá]bado|domingo|"
            r"enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|"
            r"octubre|noviembre|diciembre)\b|\b\d{1,2}/\d{1,2}\b|\bmañana\b|\bhoy\b"
        ),
    ),
    (
        "cantidad",
        re.compile(r"(?i)\bcu[aá]nt[oa]s?\b|\bhow\s+many\b|\bcu[aá]nto\b"),
        re.compile(
            r"\d|\b(?:uno|una|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|"
            r"once|doce|quince|veinte|cien|mil|ninguno|ninguna)\b",
            re.I,
        ),
    ),
)

_JSON_ONLY = re.compile(r"(?i)\bjson\b")

REPAIR_PREAMBLE = (
    "Tu respuesta anterior no entrega lo que se pidió: {detalle}. Volvé a contestar la "
    "misma pregunta desde cero, empezando en la primera frase por ese dato exacto, con el "
    "valor concreto y su unidad. Sé breve: una o dos frases, sin tablas ni listas largas "
    "salvo que el usuario las haya pedido. No repitas el análisis anterior. Si el dato no "
    "se puede establecer con certeza, decí que no lo tenés y por qué: nunca inventes un "
    "valor solo para cumplir el formato."
)


def _open_tail(text: str, opener: str, closer: str) -> bool:
    """True when ``opener`` is left unclosed at the end of the answer.

    Only the tail counts: prose that quotes an unbalanced bracket early on is a
    finished answer, while a marker open right before the cut is a truncation.
    """
    if text.count(opener) <= text.count(closer):
        return False
    tail = text[text.rfind(opener) + len(opener):]
    return closer not in tail and len(tail) <= 200


def looks_truncated(text: str) -> bool:
    """True when the answer stops mid-phrase, as a token limit would leave it.

    A sentence that merely ends in a number ("total: 9") stays untouched. The
    signal is structure left open by the cut: odd ``**`` or code fence, an
    unclosed bracket at the tail, or a markdown table row cut mid-cell.
    """
    body = (text or "").rstrip()
    if not body:
        return False
    if body.count("**") % 2 == 1 or body.count("```") % 2 == 1:
        return True
    # A finished sentence settles it: quoting an unbalanced bracket is not a cut.
    if body.endswith(_TERMINALS):
        return False
    if _open_tail(body, "(", ")") or _open_tail(body, "[", "]"):
        return True
    last_line = body.splitlines()[-1].strip()
    return last_line.startswith("|") and not last_line.endswith("|")


def _echo_words(text: str) -> str:
    """Palabras en minúscula y sin tildes, para comparar dos mensajes."""
    plain = "".join(
        ch for ch in unicodedata.normalize("NFKD", text or "")
        if not unicodedata.combining(ch)
    )
    return " ".join(re.findall(r"[^\W_]+", plain.casefold()))


def is_echo(question: str, answer: str) -> bool:
    """True when the answer only repeats the user's message.

    A provider can return the task itself as if it were the answer. That is
    never a reply to a real question, so the caller asks again instead of
    showing it. Short chat lines ("hola" -> "Hola") are normal answers.
    """
    asked = _echo_words(question)
    replied = _echo_words(answer)
    if not asked or not replied or replied != asked:
        return False
    if len(asked.split()) < 2:
        return False
    from .gap_research import is_chat_only
    return not is_chat_only(question)


def wants_structured_output(messages: list[dict[str, str]]) -> bool:
    """True when the caller asked for JSON: those answers are parsed, not read.

    Any mention of JSON in the system context or the task disables the natural
    language checks, so planners and file generation keep their exact format.
    """
    for item in messages:
        content = item.get("content")
        if isinstance(content, str) and _JSON_ONLY.search(content):
            return True
    return False


def asked_datums(question: str) -> list[tuple[str, re.Pattern[str]]]:
    """Datums the question asks for, in the order they are checked.

    "Cuánto" alone is generic: when the question names a specific datum (a
    duration, a price, a date) only that one is required, so a single gap is
    reported and the repair instruction stays precise.
    """
    matched = [(name, expected) for name, asked, expected in _FAMILIES if asked.search(question or "")]
    specific = [item for item in matched if item[0] != "cantidad"]
    return specific or matched


def quality_gaps(question: str, answer: str) -> list[str]:
    """What the answer is missing with respect to what the question asked.

    Only the asked datums are checked, so a normal prose answer with no units
    in the question yields no gap and no extra model call.
    """
    gaps = []
    for name, expected in asked_datums(question):
        if not expected.search(answer or ""):
            gaps.append("falta " + name)
    return gaps


def repair_instruction(gaps: list[str]) -> str:
    return REPAIR_PREAMBLE.format(detalle="; ".join(gaps))


def _score(question: str, answer: str) -> int:
    return len(quality_gaps(question, answer)) + (1 if looks_truncated(answer) else 0)


def refine(question: str, answer: str, ask, structured: bool = False) -> str:
    """Check the answer against the question and repair it once if it is short.

    ``ask`` receives the repair instruction and returns a new answer. A repair
    only replaces the original when it reduces the number of gaps: a worse or
    failed attempt never destroys a usable answer, and the extra model call is
    bounded to one.
    """
    if structured or not (answer or "").strip():
        return answer
    gaps = quality_gaps(question, answer)
    if not gaps:
        return answer
    try:
        repaired = ask(repair_instruction(gaps))
    except Exception:  # transport or routing failures keep the valid answer
        return answer
    if not isinstance(repaired, str) or not repaired.strip():
        return answer
    repaired = repaired.strip()
    return repaired if _score(question, repaired) < _score(question, answer) else answer
