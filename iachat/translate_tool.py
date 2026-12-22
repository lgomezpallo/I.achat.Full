"""Explicit translation requests for text, documents, photos and transcripts.

Only clear translation orders with a target language reach this module. The
model writes the translation with a strict prompt that forbids comments or
extra content. Long texts and translated attachments also become a
downloadable text file in the owner's workspace.
"""
from __future__ import annotations

import re
import unicodedata

MAX_SOURCE_CHARS = 12_000
CHUNK_CHARS = 4_000
INLINE_PREVIEW_CHARS = 2_200
PREVIEW_CHARS = 2_000

# Folded language names (no accents, lowercase) -> display name.
LANGUAGES = {
    "espanol": "español",
    "castellano": "español",
    "spanish": "español",
    "ingles": "inglés",
    "english": "inglés",
    "frances": "francés",
    "french": "francés",
    "portugues": "portugués",
    "portuguese": "portugués",
    "italiano": "italiano",
    "italian": "italiano",
    "aleman": "alemán",
    "german": "alemán",
    "japones": "japonés",
    "japanese": "japonés",
    "chino": "chino",
    "chinese": "chino",
    "mandarin": "chino",
    "coreano": "coreano",
    "korean": "coreano",
    "ruso": "ruso",
    "russian": "ruso",
    "arabe": "árabe",
    "arabic": "árabe",
    "neerlandes": "neerlandés",
    "holandes": "neerlandés",
    "dutch": "neerlandés",
    "polaco": "polaco",
    "polish": "polaco",
    "turco": "turco",
    "turkish": "turco",
    "hindi": "hindi",
    "hebreo": "hebreo",
    "hebrew": "hebreo",
    "griego": "griego",
    "greek": "griego",
    "sueco": "sueco",
    "swedish": "sueco",
    "ucraniano": "ucraniano",
    "ukrainian": "ucraniano",
    "catalan": "catalán",
    "gallego": "gallego",
    "galician": "gallego",
    "euskera": "euskera",
    "vasco": "euskera",
    "basque": "euskera",
    "noruego": "noruego",
    "norwegian": "noruego",
    "danes": "danés",
    "danish": "danés",
    "fines": "finés",
    "finnish": "finés",
    "checo": "checo",
    "czech": "checo",
    "rumano": "rumano",
    "romanian": "rumano",
    "hungaro": "húngaro",
    "hungarian": "húngaro",
    "persa": "persa",
    "farsi": "persa",
    "persian": "persa",
    "indonesio": "indonesio",
    "vietnamita": "vietnamita",
    "tailandes": "tailandés",
    "bengali": "bengalí",
}
_LANG_KEYS = sorted(LANGUAGES, key=len, reverse=True)
_LANG_SET = set(LANGUAGES)
_TARGET = re.compile(
    r"\b(?:al|a|to|into|en|hacia)\s+(?:(?:el|la|the)\s+)?("
    + "|".join(re.escape(key) for key in _LANG_KEYS) + r")\b"
)
_VERB = re.compile(
    r"\b(?:traduc\w*|translate|converti\w*|convertir|pasa\w*|pasar)\b"
)
_QUESTION_START = re.compile(
    r"^\s*[¿]?\s*(?:como|que|que\s+es|how|what|cuando|why|para\s+que)\b"
)
_FILLER_ONLY = re.compile(
    r"^\s*(?:esto|eso|este\s+texto|el\s+texto|esta\s+frase|este\s+mensaje|"
    r"lo\s+siguiente|this|that|this\s+text|it)(?:\s+(?:por\s+favor|please))?\s*$"
)
_COMMAND_WORDS = {
    "por", "favor", "traducime", "traduci", "traducir", "traduce", "traducilo",
    "traducila", "traducemelo", "translate", "esto", "este", "texto", "el", "la",
    "lo", "siguiente", "para", "mi", "me", "podrias", "podes", "quiero",
    "necesito", "estas", "palabras", "frase", "oracion", "mensaje", "please",
    "this", "text", "the", "to", "del", "de", "en", "a", "al", "hacia", "into",
    "pasame", "pasalo", "pasa", "pasar", "pasá", "converti", "convertir",
    "convertime", "convertilo", "decilo", "decime",
}
_REFERENCE_WORDS = {
    "tu", "respuesta", "anterior", "ultima", "ultimo", "lo", "que",
    "dijiste", "respondiste", "escribiste", "mensaje", "siguiente", "estas",
    "estos", "estas", "palabras", "frase", "oracion", "eso", "aquel",
    "aquello", "mi", "para", "por", "favor", "please", "podrias", "podes",
    "quiero", "necesito", "this", "that", "it", "your", "answer",
    "response", "last", "message", "said", "wrote", "what", "the", "text",
    "los", "las", "un", "una", "documento", "documentos", "archivo",
    "archivos", "foto", "fotos", "imagen", "imagenes", "audio", "pdf",
    "captura", "pantalla", "adjunto", "adjuntos", "transcripcion",
}
# The last block may be cut at the storage limit, so accept a missing closing tag.
_SECTION = re.compile(
    r"\[(?:DOCUMENTO|AUDIO): (.*?)\]\n(.*?)(?:\n\[/(?:DOCUMENTO|AUDIO)\]|\Z)", re.S
)
_ASSISTANT_REQUEST = re.compile(
    r"\b(?:tu\s+respuesta|respuesta\s+anterior|lo\s+que\s+(?:dijiste|respondiste|escribiste)|"
    r"your\s+(?:answer|response)|what\s+you\s+(?:said|wrote))\b"
)


class TranslationError(RuntimeError):
    """Safe, short error code; it never contains the text or credentials."""


class TranslationRequest:
    __slots__ = ("target", "source", "from_context")

    def __init__(self, target: str, source: str | None = None,
                 from_context: bool = False) -> None:
        self.target = target
        self.source = source
        self.from_context = from_context


def _fold(value: str) -> str:
    text = unicodedata.normalize("NFD", str(value or ""))
    return "".join(ch for ch in text if unicodedata.category(ch) != "Mn").lower()


def _strip_wrapping(value: str) -> str:
    return value.strip().strip('"').strip("'").strip("«»“”").strip()


def _command_prefix_ok(folded_prefix: str) -> bool:
    words = re.findall(r"[a-z0-9]+", folded_prefix)
    if not words:
        return False
    return all(word in _COMMAND_WORDS or word in _LANG_SET for word in words)


def _inline_source(value: str, target_match) -> str | None:
    # 1. "traducí al inglés: hola mundo".
    colon = value.find(":")
    if 0 < colon <= 300 and "://" not in value[max(0, colon - 4):colon + 4]:
        if _VERB.search(_fold(value[:colon])) and _command_prefix_ok(_fold(value[:colon])):
            rest = _strip_wrapping(value[colon + 1:])
            if rest:
                return rest[:MAX_SOURCE_CHARS]
    # 2. Quoted text.
    found = []
    for pattern in (r'"([^"\n]{1,6000})"', r"“([^”\n]{1,6000})”",
                    r"«([^»\n]{1,6000})»", r"'([^'\n]{2,6000})'"):
        found += [item.strip() for item in re.findall(pattern, value) if item.strip()]
    if found:
        return max(found, key=len)[:MAX_SOURCE_CHARS]
    # 3. Text after the target language: "traducí al inglés hola mundo".
    rest = value[target_match.end():].strip(" \t,;:.-—")
    rest = re.sub(r"(?i)\s+(?:por\s+favor|please)\s*$", "", rest).strip()
    rest = _strip_wrapping(rest)
    if rest and not _FILLER_ONLY.match(_fold(rest)):
        return rest[:MAX_SOURCE_CHARS]
    return None


def translation_request(text: str) -> TranslationRequest | None:
    """Parse an explicit translation order with a target language."""
    if not isinstance(text, str):
        return None
    value = " ".join(text.split())
    if not value or len(value) > 15_000:
        return None
    folded = _fold(value)
    if not _VERB.search(folded):
        return None
    if _QUESTION_START.match(folded):
        return None
    if re.match(r"^\s*(?:la|el|una|un|los|las|the)\s+", folded):
        return None
    target_match = _TARGET.search(folded)
    if not target_match:
        return None
    target = LANGUAGES[target_match.group(1)]
    source = _inline_source(value, target_match)
    if source is None:
        # Without inline text the order must name only the command, a
        # reference or the target language; otherwise the normal chat answers
        # it (for example "Traducí cómo se dice buen día en italiano").
        for word in re.findall(r"[a-z0-9]+", folded):
            if (word in _COMMAND_WORDS or word in _LANG_SET
                    or word in _REFERENCE_WORDS
                    or re.fullmatch(r"(?:traduc\w*|translate|converti\w*|convertir|pasa\w*|pasar)", word)):
                continue
            return None
    return TranslationRequest(target=target, source=source,
                              from_context=source is None)


def sources_from_documents(document_context: str) -> list[tuple[str, str]]:
    """Extract document, scanned-PDF and audio transcript sections."""
    if not isinstance(document_context, str):
        return []
    items = []
    for name, content in _SECTION.findall(document_context):
        text = content.strip()
        if text:
            items.append((name.strip()[:180] or "documento", text))
    return items


def _clean_history_content(content) -> str:
    text = str(content or "")
    text = re.sub(r"\n\nAdjuntos: [^\n]*$", "", text).strip()
    return text


def source_from_history(history, request_text: str = "") -> str | None:
    """Pick the previous message to translate when the order names no text."""
    items = [
        item for item in list(history or [])
        if isinstance(item, dict) and item.get("role") in ("user", "assistant")
    ]
    if _ASSISTANT_REQUEST.search(_fold(request_text or "")):
        for item in reversed(items):
            if item.get("role") == "assistant":
                content = _clean_history_content(item.get("content"))
                if content:
                    return content[:MAX_SOURCE_CHARS]
    for item in reversed(items):
        if item.get("role") == "user":
            content = _clean_history_content(item.get("content"))
            if content and translation_request(content) is None:
                return content[:MAX_SOURCE_CHARS]
    for item in reversed(items):
        if item.get("role") == "assistant":
            content = _clean_history_content(item.get("content"))
            if content:
                return content[:MAX_SOURCE_CHARS]
    return None


# --- translation with the configured model --------------------------------

_PROMPT = (
    "Sos un traductor profesional. Traducí el siguiente texto al {target}. "
    "Devolvé solamente la traducción, sin comentarios, sin explicaciones y sin "
    "comillas que la envuelvan. Conservá párrafos, listas, saltos de línea y "
    "formato Markdown simple. No agregues información que no esté en el "
    "original. Si el texto ya está en {target}, devolvelo sin cambios.\n\n"
    "TEXTO A TRADUCIR:\n{text}"
)


def _split_long_paragraph(paragraph: str, limit: int) -> list[str]:
    if len(paragraph) <= limit:
        return [paragraph]
    parts = re.split(r"(?<=[.!?…;:])\s+|\n+", paragraph)
    pieces: list[str] = []
    current = ""
    for part in parts:
        part = part.strip()
        if not part:
            continue
        while len(part) > limit:
            cut = part.rfind(" ", 0, limit)
            if cut < limit // 2:
                cut = limit
            head, part = part[:cut].strip(), part[cut:].strip()
            if head:
                pieces.append(head)
        if not part:
            continue
        candidate = (current + " " + part) if current else part
        if len(candidate) <= limit:
            current = candidate
        else:
            if current:
                pieces.append(current)
            current = part
    if current:
        pieces.append(current)
    return pieces


def split_for_translation(text: str, limit: int = CHUNK_CHARS) -> list[str]:
    value = str(text or "").replace("\r\n", "\n").strip()
    if not value:
        return []
    if len(value) <= limit:
        return [value]
    chunks: list[str] = []
    current = ""
    for paragraph in re.split(r"\n\s*\n", value):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        for piece in _split_long_paragraph(paragraph, limit):
            candidate = (current + "\n\n" + piece) if current else piece
            if len(candidate) <= limit:
                current = candidate
            else:
                if current:
                    chunks.append(current)
                current = piece
    if current:
        chunks.append(current)
    return chunks


def _strip_fences(value: str) -> str:
    match = re.fullmatch(r"```[a-zA-Z]*\s*\n?([\s\S]*?)\n?```", value.strip())
    return match.group(1).strip() if match else value.strip()


def translate_text(backend, text: str, target: str) -> str:
    """Translate one text block; raise TranslationError when the model fails."""
    source = str(text or "").strip()
    if not source:
        return ""
    translated = []
    for chunk in split_for_translation(source[:MAX_SOURCE_CHARS]):
        try:
            raw = backend.answer([
                {"role": "user", "content": _PROMPT.format(target=target, text=chunk)},
            ])
        except Exception as exc:
            raise TranslationError("translation_provider_failed") from exc
        if not isinstance(raw, str) or not raw.strip():
            raise TranslationError("translation_empty")
        translated.append(_strip_fences(raw))
    return "\n\n".join(translated)


def translate_items(backend, items: list[tuple[str, str]],
                    target: str) -> list[tuple[str, str, bool]]:
    """Return ``[(name, translated, truncated)]``; raise TranslationError."""
    results = []
    for name, text in items:
        clean = str(text or "").strip()
        if not clean:
            continue
        truncated = len(clean) > MAX_SOURCE_CHARS
        translated = translate_text(backend, clean[:MAX_SOURCE_CHARS], target)
        results.append((name, translated, truncated))
    if not results:
        raise TranslationError("translation_empty")
    return results


def translation_filename(source_name: str, target: str = "texto") -> str:
    base = str(source_name or "texto").strip()
    if _fold(base) in ("texto", "texto anterior"):
        base = "texto"
    base = re.sub(r"\.(?:txt|md|csv|json|html|pdf|docx|xlsx)$", "", base, flags=re.I)
    folded_target = re.sub(r"[^\w\-]+", "", _fold(str(target or "")).strip()) or "otro-idioma"
    safe_stem = re.sub(r"[^\w .()\-]+", "-", base, flags=re.UNICODE).strip(" .-") or "texto"
    tail = "-al-" + folded_target + ".txt"
    room = 80 - len("traduccion-") - len(tail)
    safe_stem = safe_stem[:max(1, room)].rstrip(" .-") or "texto"
    return ("traduccion-" + safe_stem + tail)[:80]


def translation_answer(results: list[tuple[str, str, bool, dict | None]],
                       target: str) -> str:
    """Markdown answer for inline text, documents, photos or transcripts."""
    parts = []
    for name, translated, truncated, file_info in results:
        from_text = _fold(str(name or "")) in ("texto", "texto anterior")
        body = str(translated or "").strip()
        if from_text and not file_info and not truncated:
            # A short inline text is answered with the translation itself.
            parts.append(body)
            continue
        label = "" if from_text else " de " + str(name)
        heading = "**Traducción al " + target + label + ":**"
        if truncated:
            body += "\n\n(El texto original era más largo: traduje la primera parte.)"
        if file_info and len(body) > INLINE_PREVIEW_CHARS:
            body = body[:PREVIEW_CHARS].rstrip() + "\n\n…"
        if file_info:
            body += "\n\n[Descargar traducción](/api/files/" + str(file_info["id"]) + "/download)"
        parts.append(heading + "\n\n" + body)
    if not parts:
        return "No encontré texto para traducir."
    return "\n\n".join(parts)


def translation_failure_answer() -> str:
    return (
        "No pude traducir ahora: el proveedor de IA no respondió o no está "
        "disponible. Probá de nuevo en un minuto."
    )
