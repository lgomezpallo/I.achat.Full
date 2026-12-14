"""Detect when an answer admits a missing detail and asks for one more search.

The model can reply with a line like ``BUSCAR: formación River Plate hoy`` when
the evidence it received does not cover part of the question. IAchat reads that
line, runs bounded extra searches and asks again, so the user sees the datum
instead of an apology. Searching continues while the answer admits the gap. A plain hedge ("no he podido verificar") is treated the
same way: the answer said the data is missing, so the app searches before it
keeps that answer. The same applies to an answer that only offers to look it up
("decime y lo busco"): the offer is not the datum.
"""
from __future__ import annotations

import re

# One marker per answer, deliberately narrow: the query is data, not prose.
SEARCH_REQUEST = re.compile(r"(?im)^[ \t>*\-]*\[?BUSCAR:\s*([^\]\n]{1,300})\]?[ \t]*$")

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


def requested_search(answer: str) -> str:
    """The query the model asked for, or an empty string."""
    if not isinstance(answer, str):
        return ""
    match = SEARCH_REQUEST.search(answer)
    return " ".join(match.group(1).split()) if match else ""


def strip_search_request(answer: str) -> str:
    """Remove the tool line so the user never reads it."""
    if not isinstance(answer, str):
        return ""
    if not SEARCH_REQUEST.search(answer):
        return answer
    cleaned = SEARCH_REQUEST.sub("", answer)
    return re.sub(r"\n{3,}", "\n\n", cleaned).strip()


def admits_missing_detail(answer: str) -> bool:
    """True when the answer says the asked detail is not available."""
    return bool(UNCERTAINTY.search(answer or ""))


def uncertainty_hits(answer: str) -> int:
    """How many separate hedges the answer contains; used to compare attempts."""
    return len(UNCERTAINTY.findall(answer or ""))


def followup_query(question: str, answer: str) -> str:
    """The query for the extra search, or ``""`` when no search is needed.

    An explicit request from the model wins. Otherwise a plain hedge re-searches
    the user's own question, because the answer just said it lacks the data.
    """
    explicit = requested_search(answer)
    if explicit:
        return explicit[:300]
    if admits_missing_detail(answer):
        return " ".join((question or "").split())[:300]
    return ""


MAX_EXTRA_SEARCHES = 3


def more_useful(candidate: str, current: str) -> bool:
    """Keep a retry when it hedges less, or hedges the same and says more.

    A retry that adds real content without adding excuses is progress even if
    it keeps one short caveat, so length breaks the tie.
    """
    if not isinstance(candidate, str):
        return False
    text = candidate.strip()
    if len(text) < 40:
        return False
    candidate_hits = uncertainty_hits(text)
    current_hits = uncertainty_hits(current)
    if candidate_hits < current_hits:
        return True
    return candidate_hits == current_hits and len(text) > len((current or "").strip()) + 120


def widen_query(question: str, attempt: int) -> str:
    """The query for the n-th extra search: the user's words, then more detail.

    Repeating the same query cannot fix the same gap, so each extra attempt asks
    for the parts a person expects next: specs, then setup and care.
    """
    base = " ".join((question or "").split())[:200]
    if attempt <= 1 or not base:
        return base[:300]
    extra = "características especificaciones" if attempt == 2 else "manual instrucciones cuidado"
    return f"{base} {extra}"[:300]


def better_after_search(previous: str, candidate: str) -> bool:
    """Keep the retry only when it hedges less and still says something."""
    if not isinstance(candidate, str) or len(candidate.strip()) < 40:
        return False
    return uncertainty_hits(candidate) < uncertainty_hits(previous)
