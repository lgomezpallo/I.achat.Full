"""Detect when an answer leaves the user without help and asks for another search.

The model can reply with a line like ``BUSCAR: formación River Plate hoy`` when
the evidence it received does not cover part of the question. IAchat reads that
line, runs bounded extra searches and asks again, so the user sees the datum
instead of an apology. Searching continues while the answer admits the gap. A
plain hedge ("no he podido verificar") is treated the same way: the answer said
the data is missing, so the app searches before it keeps that answer. The same
applies to an answer that only offers to look it up ("decime y lo busco"), and
to an answer that helps with nothing at all: only a dependence ("depende del
modelo"), a refusal, or the question back with no content.
"""
from __future__ import annotations

import re

# One marker per answer, deliberately narrow: the query is data, not prose.
SEARCH_REQUEST = re.compile(r"(?im)^[ \t>*\-]*\[?BUSCAR:\s*([^\]\n]{1,300})\]?[ \t]*$")
# Models also append the marker to the last sentence instead of a new line:
# "...para la final. BUSCAR: consulta más específica". Inline matching is
# uppercase only so the word never matches ordinary prose.
INLINE_SEARCH_REQUEST = re.compile(
    r"(?m)[ \t]+\[?BUSCAR:\s*([^\]\n]{1,300})\]?[ \t]*\.?[ \t]*$"
)
_MARKERS = (SEARCH_REQUEST, INLINE_SEARCH_REQUEST)
# The prompt asks for a real query; when the model only echoes the
# instruction, the user's own words are the better search.
_PLACEHOLDER_QUERY = re.compile(
    r"(?i)^(?:consulta|b[uú]squeda|query)\s+(?:m[aá]s\s+)?espec[ií]fica\s*$"
)

# Phrases that admit the requested detail is not in the answer. They describe
# a missing fact, not a style, so a second search is always worthwhile.
UNCERTAINTY = re.compile(
    r"(?i)\b(?:"
    r"no\s+(?:he\s+podido|pude|puedo|logr[eé]|consegu[ií])\s+"
    r"(?:verificar|confirmar|comprobar|chequear|encontrar|dar\s+con)|"
    r"no\s+tengo\s+(?:informaci[oó]n|datos|certeza|detalles|el\s+dato)|"
    r"no\s+dispongo\s+de|"
    r"no\s+cuento\s+con\s+(?:informaci[oó]n|datos|detalles)|"
    r"no\s+encontr[eé]\s+(?:informaci[oó]n|datos|el\s+dato|detalles)|"
    r"no\s+hay\s+(?:informaci[oó]n|datos)\s+(?:disponible|verificad|confirmad)|"
    r"no\s+(?:est[aá]|queda)\s+(?:verificado|confirmado)|"
    r"sin\s+(?:confirmar|verificar)|"
    r"no\s+se\s+pudo\s+(?:confirmar|verificar)|"
    # Offering to search instead of searching leaves the user with no datum.
    r"(?:lo|la|los|las)\s+buscar[eé]\b|"
    r"puedo\s+buscar(?:l[oa]s?|te)|"
    r"si\s+(?:quer[eé]s|dese[aá]s|necesit[aá]s)[^.\n]{0,80}\bbusc"
    r")\b"
)

# A reply can help with nothing without ever saying "no tengo información": it
# can name only a dependence, refuse, or ask the question back. These are
# structural signals, so the check works for any topic.
EVASION = re.compile(
    r"(?i)\b(?:"
    r"eso\s+depende|depende\s+(?:de|del|mucho|bastante)|\bdepende\b|"
    r"no\s+(?:s[eé]|sabr[ií]a|lo\s+s[eé]|estoy\s+seguro|tengo\s+forma)|\bni\s+idea|"
    r"no\s+(?:puedo|podr[ií]a)\s+(?:ayudarte|ayudar|decirte|decir|saber)|\bsin\s+idea"
    r")\b"
)

# A chat message is not a request for help with a topic: nothing to look up.
CHAT_ONLY = re.compile(
    r"(?i)^(?:hola|buenas|buen\s+d[ií]a|buenas\s+(?:tardes|noches)|gracias|"
    r"muchas\s+gracias|ok|okey|dale|perfecto|genial|listo|de\s+acuerdo|tal\s+vez|"
    r"jaja\w*|chau|adi[oó]s|nos\s+vemos|te\s+agradezco|s[ií]|no|claro|buen[ií]simo)"
)


def is_chat_only(question: str) -> bool:
    """True when the message is only chat, so there is nothing to look up.

    Shared with the planner: a greeting, a thanks or a one-word reply is
    conversation, not a request for information about a topic.
    """
    text = " ".join((question or "").split()).strip(" .!?¡¿,;:")
    words = re.findall(r"[^\W\d_]+", text, flags=re.UNICODE)
    if len(words) < 2:
        return True
    return bool(CHAT_ONLY.fullmatch(text))


def requested_search(answer: str) -> str:
    """The query the model asked for, or an empty string."""
    if not isinstance(answer, str):
        return ""
    for marker in _MARKERS:
        match = marker.search(answer)
        if match:
            return " ".join(match.group(1).split())
    return ""


def strip_search_request(answer: str) -> str:
    """Remove the tool line so the user never reads it."""
    if not isinstance(answer, str):
        return ""
    cleaned = answer
    for marker in _MARKERS:
        cleaned = marker.sub("", cleaned)
    if cleaned == answer:
        return answer
    return re.sub(r"\n{3,}", "\n\n", cleaned).strip()


def is_thin(answer: str, question: str = "") -> bool:
    """True when the answer helps with nothing, whatever the topic is.

    A short reply that only names a dependence or refuses to help leaves the
    user where they started. A reply with a concrete figure, or with enough
    content to be useful, is not thin: a question back is a step forward, not an
    empty answer. Chat messages are exempt: a short answer is right there.
    """
    if question and is_chat_only(question):
        return False
    text = (answer or "").strip()
    if not text:
        return True
    body = re.sub(r"https?://\S+", " ", text)
    if len(body) > 320:
        return False
    if re.search(r"\d", body) and not EVASION.search(body[:200]):
        return False  # a concrete figure is already help
    return bool(EVASION.search(body[:200])) and len(body) < 280


def admits_missing_detail(answer: str, question: str = "") -> bool:
    """True when the answer says the asked detail is not available.

    An answer empty of help counts too: an apology, a bare dependence and the
    question back are the same failure for the user.
    """
    return bool(UNCERTAINTY.search(answer or "")) or is_thin(answer, question)


def uncertainty_hits(answer: str) -> int:
    """How many separate hedges the answer contains; used to compare attempts."""
    return len(UNCERTAINTY.findall(answer or ""))


def followup_query(question: str, answer: str) -> str:
    """The query for the extra search, or ``""`` when no search is needed.

    An explicit request from the model wins. Otherwise an answer with no help
    re-searches the user's own question, because the answer just said it lacks
    the data. Chat messages never trigger a search.
    """
    explicit = requested_search(answer)
    if explicit and not _PLACEHOLDER_QUERY.match(explicit):
        return explicit[:300]
    if is_chat_only(question):
        return ""
    # A request for a text or explanation uses the model's knowledge: more
    # searching cannot supply a written piece when the evidence is only snippets.
    from .web_planner import is_general_content_request
    from .word_count import is_word_count_question
    from .tools import is_tool_request
    if (is_general_content_request(question) or is_word_count_question(question)
            or is_tool_request(question)):
        return ""
    # A placeholder marker still says the evidence was not enough.
    if explicit or admits_missing_detail(answer, question):
        return " ".join((question or "").split())[:300]
    return ""


# Each extra search costs one search plus one full answer. Two is enough to
# recover a missing datum without making the user wait through a long chain.
MAX_EXTRA_SEARCHES = 1


def more_useful(candidate: str, current: str) -> bool:
    """Keep a retry when it hedges less, or when it finally says something.

    A retry that adds real content without adding excuses is progress even if
    it keeps one short caveat, so length breaks the tie.
    """
    if not isinstance(candidate, str):
        return False
    text = candidate.strip()
    if len(text) < 25:
        return False
    # A retry that helps with nothing never replaces the current answer.
    if is_thin(text) and not is_thin(current):
        return False
    candidate_hits = uncertainty_hits(text)
    current_hits = uncertainty_hits(current)
    if candidate_hits < current_hits:
        return True
    # Same caveats, but now the answer actually says something useful.
    if is_thin(current) and not is_thin(text) and len(text) >= 40:
        return True
    return candidate_hits == current_hits and len(text) > len((current or "").strip()) + 120


def widen_query(question: str, attempt: int) -> str:
    """The query for the n-th extra search: the user's words, then more detail.

    Repeating the same query cannot fix the same gap, so each extra attempt asks
    for the parts a person expects next: specs, then use and care.
    """
    base = " ".join((question or "").split())[:200]
    if attempt <= 1 or not base:
        return base[:300]
    extra = ("características especificaciones detalles" if attempt == 2
             else "cómo se usa configuración problemas solución")
    return f"{base} {extra}"[:300]


def better_after_search(previous: str, candidate: str) -> bool:
    """Keep the retry only when it hedges less and still says something."""
    if not isinstance(candidate, str) or len(candidate.strip()) < 40:
        return False
    return uncertainty_hits(candidate) < uncertainty_hits(previous)
