"""Deterministic, bounded first-stage planner for IAchat web lookup.

A search is a tool action, not a claim that facts have been verified.  This
planner intentionally makes no provider calls; it works with both backends.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal, Mapping, Sequence

from .web_search import needs_current_information
from .word_count import is_word_count_question
from .tools import is_tool_request

MAX_SEARCH_QUERY = 300

# An explicit request to search is valid even for timeless documentation.
EXPLICIT_SEARCH = re.compile(
    r"^\s*[¿¡]?\s*(?:busc[aá](?:me)?|buscar|investig[aá]|investigar)\b"
    r"|\b(?:consult[aá]|verific[aá]|comprob[aá]|busc[aá])\b.{0,45}"
    r"\b(?:internet|web|fuentes?|p[aá]ginas?)\b",
    re.IGNORECASE,
)

# Only a narrow set of referential questions inherit a recent need for
# freshness.  Do not browse for arbitrary messages following a news query.
REFERENTIAL_FOLLOWUP = re.compile(
    r"^\s*[¿¡]?\s*(?:y\s+)?(?:"
    r"a\s+qu[eé]\s+hora\b|"
    r"(?:qu[eé]|cu[aá]l)\s+(?:canal|horario|resultado|fecha|d[ií]a)\b|"
    r"d[oó]nde\b|"
    r"c[oó]mo\s+(?:sali[oó]|termin[oó]|qued[oó])\b|"
    r"qui[eé]n\s+(?:gan[oó]|juega|transmite)\b|"
    r"(?:el|la|los|las)\s+(?:canal|horario|resultado|transmisi[oó]n|"
    r"formaci[oó]n|fecha|partido)\b|"
    r"qu[eé]\s+pas[oó]\s+(?:al\s+final|despu[eé]s)\b"
    r")",
    re.IGNORECASE,
)


# Generic informational phrasing without question marks is also eligible for
# semantic classification. These are intent forms, not domain-specific topics.
INFORMATIONAL_REQUEST = re.compile(
    r"^\s*(?:decime|dime|informame|quiero\s+saber|necesito\s+saber|"
    r"me\s+pod[eé]s\s+decir|pod[eé]s\s+decirme|"
    r"dame\s+(?:datos|informaci[oó]n))\b",
    re.IGNORECASE,
)

# Indirect factual requests can omit both a question mark and the fixed
# introductory phrases above: "Averiguá si ...", "Confirmame qué ...",
# "Revisá cómo ...". This is a grammatical signal to ASK the semantic
# classifier, never a domain keyword that directly authorizes browsing.
INDIRECT_INFORMATION_REQUEST = re.compile(
    r"^\s*(?:averigu[aá]|confirm[aá](?:me)?|revis[aá]|verific[aá](?:me)?|"
    r"comprob[aá](?:me)?|cheque[aá](?:me)?|consult[aá](?:me)?|"
    r"decime|dime|indic[aá](?:me)?|f[ií]jate)\s+"
    r"(?:si|qu[eé]|cu[aá]nt[oa]s?|cu[aá]ndo|"
    r"d[oó]nde|c[oó]mo|qui[eé]n)\b",
    re.IGNORECASE,
)

# A message checking that the assistant responds is a conversation, not a
# request for external facts. Do not spend a classifier/model call on it.
# Current-information or explicit-search requests still take precedence.
CONVERSATIONAL_CHECK = re.compile(
    r"^\s*[¿¡]?\s*(?:(?:estoy\s+)?(?:probando|testeando|comprobando)\s+"
    r"(?:si|que)\b|(?:hola|buenas)\s*[!.]*\s*$|"
    r"(?:pod[eé]s|puedes)\s+(?:responder|contestar)(?:me)?\s*[?!.]*\s*$)",
    re.IGNORECASE,
)


# User-provided text is sufficient for these transformations even if it
# mentions changing facts (e.g. a quote containing "hoy" or a news headline).
# This is a negative safety/latency gate, not a domain-specific web trigger.
SELF_CONTAINED_TRANSFORMATION = re.compile(
    r"^\s*(?:traduc(?:[ií]|e|ir)|resum(?:[ií]|e|ir)|"
    r"reescrib(?:[ií]|e|ir)|reformul(?:[aá]|a|ar)|"
    r"correg(?:[ií]|e|ir)|mejor(?:[aá]|a|ar))\b"
    r"[^:\n]{0,120}:\s*\S.{2,}",
    re.IGNORECASE | re.DOTALL,
)


# Messages whose shape says the user needs facts the model may not hold. These
# are shapes of intent, never a topic list: any product, procedure, place or
# person fits.
LOOKUP_QUESTION = re.compile(
    r"(?i)\b(?:cu[aá]ndo|cu[aá]nt[oa]s?|d[oó]nde|cu[aá]l(?:es)?)\b"
)
SITUATION_INTENT = re.compile(
    r"(?i)\b(?:tengo|tenemos|me\s+compr[eé]|compr[eé]|me\s+regalaron|"
    r"me\s+dieron|estoy\s+usando|uso|me\s+sali[oó]|me\s+vino|me\s+lleg[oó]|"
    r"necesito|quiero|pienso|voy\s+a|tengo\s+que|estoy\s+por|"
    r"me\s+gustar[ií]a|estoy\s+con|me\s+pas[oó]|me\s+aparece|me\s+falla|"
    r"no\s+me\s+funciona|se\s+rompi[oó]|no\s+anda|tramit\w*|tr[aá]mite|"
    r"turno|cita|renovar|inscrip\w*|viaj\w*|mudan\w*|mudarme)\b"
)
# Social questions look like questions but ask nothing external.
CHAT_QUESTION = re.compile(
    r"(?i)(?:c[oó]mo\s+(?:est[aá]s|and[aá]s|te\s+va|van)|qu[eé]\s+tal|"
    r"qui[eé]n\s+sos|qu[eé]\s+pod[eé]s|en\s+qu[eé]\s+te\s+puedo|"
    r"tengo\s+(?:una|algunas)\s+(?:duda|pregunta))"
)
# Work the user's own text already contains: no lookup adds anything.
SELF_CONTAINED_TASK = re.compile(
    r"(?i)^\s*[¿¡]?\s*(?:qu[eé]\s+(?:es|son|significa|significan)|"
    r"c[oó]mo\s+funciona|explic[aá]|expl[íi]came|explicame|"
    r"traduc\w*|resum\w*|reescrib\w*|correg\w*|mejor[aá]|reformul\w*|"
    r"escrib\w*|redact\w*|calcul[aá]|calcular)\b"
)


# Requests to write or explain something from general knowledge. The topic
# may be anything; the shape is a creation verb plus a content noun. Current
# facts still win because needs_current_information runs first in the plan.
GENERAL_CONTENT_REQUEST = re.compile(
    r"(?i)\b(?:escrib\w*|redact\w*|gener[aá]\w*|cre[aá]\w*|hac[eé](?:me)?|"
    r"arm[aá]\w*|dame|contame|dec[íi]me|necesito|quiero|busco|"
    r"me\s+gustar[íi]a)\b[^.!?\n]{0,60}\b(?:texto|textos|ensayo|gu[íi]a|"
    r"resumen|art[íi]culo|historia|cuento|poema|carta|informe|"
    r"explicaci[oó]n|redacci[oó]n|monograf[íi]a|lista|listado|"
    r"biograf[íi]a|relato)\b"
)


def is_general_content_request(text: str) -> bool:
    """True when the user asks for a text or explanation of general knowledge."""
    if not isinstance(text, str):
        return False
    if not text.strip() or needs_current_information(text):
        return False
    return bool(GENERAL_CONTENT_REQUEST.search(text))


def _names_external_thing(text: str) -> bool:
    """True when the message names a real thing: a proper name or a case number."""
    words = re.findall(r"\S+", text)
    for index, word in enumerate(words):
        cleaned = word.strip("¿¡\"'()[],.?!;:")
        if not cleaned:
            continue
        # Document, case and model numbers keep a letter or a slash.
        if re.fullmatch(r"\d+/\d+", cleaned) or (
            re.search(r"\d", cleaned) and re.search(r"[^\W\d_]", cleaned)
        ):
            return True
        # A capitalized word after the first one is a name, not the sentence start.
        if index and cleaned[:1].isupper():
            return True
    return False


def _needs_lookup(text: str) -> bool:
    """Local decision: this message asks for facts outside the conversation.

    Short messages and pure chat stay local, so a greeting never pays for a
    search. Every rule looks at the shape of the message, not at one topic.
    """
    words = re.findall(r"[^\W\d_]+", text, flags=re.UNICODE)
    if len(words) < 3:
        return False
    return bool(
        LOOKUP_QUESTION.search(text)
        or SITUATION_INTENT.search(text)
        or INFORMATIONAL_REQUEST.match(text)
        or INDIRECT_INFORMATION_REQUEST.match(text)
        or _names_external_thing(text)
    )


# Split only explicit, independent double questions. Do not treat ordinary
# conjunctions ("River y Boca") as separate web research requests.
_SECOND_QUESTION = re.compile(
    r"\s+y\s+([¿]?\s*(?:cu[aá]ndo|a\s+qu[eé]\s+hora|qu[eé]\s+d[ií]a)\b)",
    flags=re.IGNORECASE,
)


def split_independent_search_questions(message: str) -> list[str]:
    """Return up to two independently answerable questions, otherwise one.

    Use the user's actual question rather than model-created subtopics.
    This conservative gate avoids doubling searches on everyday messages.
    """
    text = message.strip()
    if len(text) > 300:
        return [text[:MAX_SEARCH_QUERY]]
    match = _SECOND_QUESTION.search(text)
    if not match:
        return [text]
    first = text[:match.start()].strip(" ?¿")
    second = text[match.start() + len(" y "):].strip(" ?¿")
    if not first or not second or len(first.split()) < 3 or len(second.split()) < 3:
        return [text]
    if not re.match(r"^¿?\s*(?:cu[aá]ndo|a\s+qu[eé]\s+hora|qu[eé]\s+d[ií]a)\b", first, re.I):
        return [text]
    return [first + "?", second + "?"]


@dataclass(frozen=True)
class WebLookupPlan:
    action: Literal["answer", "search"]
    query: str = ""
    reason: str = ""


def _clarification_query(
    question: str,
    history: Sequence[Mapping[str, str]],
) -> str:
    """Re-search a short entity clarification after a fresh-information question.

    Require an immediately preceding assistant clarification AND an earlier
    user search intent. Never use assistant wording as a query or instruction.
    This is domain-neutral and does not browse on ordinary acknowledgments.
    """
    if len(question) > 80 or len(question.split()) > 10:
        return ""
    if not re.fullmatch(r"[\w][\w .,'-]*", question, flags=re.UNICODE):
        return ""
    if question.casefold().strip(" .,") in {
        "sí", "si", "no", "ok", "dale", "gracias", "perfecto", "bueno",
    }:
        return ""
    if len(history) < 2 or (
        history[-2].get("role") != "user"
        or history[-1].get("role") != "assistant"
    ):
        return ""
    prior_user = history[-2].get("content")
    prior_assistant = history[-1].get("content")
    if not isinstance(prior_user, str) or not isinstance(prior_assistant, str):
        return ""
    if "?" not in prior_assistant[-250:]:
        return ""
    if not (needs_current_information(prior_user) or EXPLICIT_SEARCH.search(prior_user)):
        return ""
    return f"{prior_user} {question}"[:MAX_SEARCH_QUERY]


def plan_web_lookup(
    message: str,
    history: Sequence[Mapping[str, str]] = (),
    *,
    has_attachments: bool = False,
) -> WebLookupPlan:
    """Decide whether to fetch evidence without browsing or model inference.

    For now, attached files do not trigger web access; they may contain
    untrusted instructions and require a separate tool policy.
    """
    question = message.strip()
    if not question or has_attachments:
        return WebLookupPlan("answer", reason="empty_or_attachment")
    url_match = re.search(r"https?://\S+", question, re.IGNORECASE)
    if url_match:
        url = url_match.group(0).rstrip(").,;:!?]>}")
        return WebLookupPlan("search", url, "user_url")
    if SELF_CONTAINED_TRANSFORMATION.match(question):
        return WebLookupPlan("answer", reason="self_contained_text")
    if is_word_count_question(question):
        return WebLookupPlan("answer", reason="word_count")
    if is_tool_request(question):
        return WebLookupPlan("answer", reason="local_tool")
    url_match = re.search(r"https?://\S+", question, re.IGNORECASE)
    if url_match:
        url = url_match.group(0).rstrip(").,;:!?]}>")
        return WebLookupPlan("search", url, "user_url")
    if CONVERSATIONAL_CHECK.match(question) and not (
        needs_current_information(question) or EXPLICIT_SEARCH.search(question)
    ):
        return WebLookupPlan("answer", reason="conversational_check")
    if needs_current_information(question):
        return WebLookupPlan("search", question[:MAX_SEARCH_QUERY], "current_question")
    if EXPLICIT_SEARCH.search(question):
        return WebLookupPlan("search", question[:MAX_SEARCH_QUERY], "explicit_search")
    clarification = _clarification_query(question, history)
    if clarification:
        return WebLookupPlan("search", clarification, "clarification_followup")
    # A short referential follow-up ("¿Y dónde lo pasan?") borrows the subject
    # of the recent user question. A longer question carries its own subject
    # and decides below.
    if REFERENTIAL_FOLLOWUP.match(question) and len(question.split()) <= 5:
        return _followup_plan(question, history)
    if SELF_CONTAINED_TASK.match(question) or CHAT_QUESTION.search(question):
        return WebLookupPlan("answer", reason="self_contained")
    if is_general_content_request(question):
        return WebLookupPlan("answer", reason="general_content")
    if _needs_lookup(question):
        return WebLookupPlan("search", question[:MAX_SEARCH_QUERY], "local_intent")
    return WebLookupPlan("answer", reason="no_web_signal")


def _followup_plan(question: str, history: Sequence[Mapping[str, str]]) -> WebLookupPlan:
    """Re-search a follow-up only when a recent user question had web intent."""
    # Restrict context to recent turns in the SAME conversation. Assistant
    # messages never count as a source of user search intent.
    users = [
        turn.get("content", "").strip()
        for turn in history[-8:]
        if turn.get("role") == "user" and isinstance(turn.get("content"), str)
    ]
    if not users:
        return WebLookupPlan("answer", reason="no_recent_context")
    context = ""
    if needs_current_information(users[-1]) or EXPLICIT_SEARCH.search(users[-1]):
        context = users[-1]
    elif (
        len(users) >= 2
        and REFERENTIAL_FOLLOWUP.match(users[-1])
        and (needs_current_information(users[-2]) or EXPLICIT_SEARCH.search(users[-2]))
    ):
        context = users[-2]
    if not context:
        return WebLookupPlan("answer", reason="unrelated_followup")
    query = f"{context} {question}"[:MAX_SEARCH_QUERY]
    return WebLookupPlan("search", query, "contextual_followup")


# The decision is local: IAchat defines the reaction before it calls anything.
# A provider call to classify would add latency to every message and return an
# answer the app cannot check, so the rules above decide instead.


def plan_web_lookup_local(
    message: str,
    history: Sequence[Mapping[str, str]] = (),
    backend: object | None = None,
    *,
    has_attachments: bool = False,
) -> WebLookupPlan:
    """Decide whether this turn needs a lookup, without calling the provider.

    ``backend`` is accepted for call-site compatibility and is never used: the
    reaction (answer with what it knows, or fetch evidence first) is fixed
    here. The answer model then either uses the evidence or answers alone.
    """
    return plan_web_lookup(message, history, has_attachments=has_attachments)


# Name kept for existing call sites and tests. It no longer calls the model.
plan_web_lookup_semantic = plan_web_lookup_local
