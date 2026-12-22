"""Read-aloud requests and text-to-speech with Cloudflare Workers AI voices.

Deepgram Aura-2 Spanish voices run on Workers AI with the same credentials
already used for image generation (``WORKERS_AI_API`` and the account base
URL). The MP3 is stored per owner in the chat database and served only to
its owner. When the provider is missing or fails, the answer says so.
"""
from __future__ import annotations

import logging
import os
import re
import sqlite3
import threading
import time
import unicodedata
import uuid

import httpx

from .image_tool import cloudflare_ai_run_url

logger = logging.getLogger("iachat.tts")

MODEL = "@cf/deepgram/aura-2-es"
REQUEST_TIMEOUT_S = 60.0
MAX_TEXT_CHARS = 4000
MAX_CHUNK_CHARS = 1800
MAX_AUDIO_BYTES = 8_000_000

# Spanish Aura-2 voices available on Workers AI.
VOICES = {
    "celeste": {"name": "Celeste", "gender": "femenina", "accent": "Colombia"},
    "estrella": {"name": "Estrella", "gender": "femenina", "accent": "México"},
    "carina": {"name": "Carina", "gender": "femenina", "accent": "España"},
    "diana": {"name": "Diana", "gender": "femenina", "accent": "España"},
    "selena": {"name": "Selena", "gender": "femenina", "accent": "Latinoamérica"},
    "nestor": {"name": "Néstor", "gender": "masculina", "accent": "España"},
    "alvaro": {"name": "Álvaro", "gender": "masculina", "accent": "España"},
    "sirio": {"name": "Sirio", "gender": "masculina", "accent": "México"},
    "javier": {"name": "Javier", "gender": "masculina", "accent": "Latinoamérica"},
    "aquila": {"name": "Áquila", "gender": "masculina", "accent": "Latinoamérica"},
}
DEFAULT_VOICE = "celeste"
FEMALE_VOICE = "celeste"
MALE_VOICE = "nestor"


class TtsError(RuntimeError):
    """Safe, short error code; it never contains text or credentials."""


def _fold(value: str) -> str:
    text = unicodedata.normalize("NFD", str(value or ""))
    return "".join(ch for ch in text if unicodedata.category(ch) != "Mn").lower()


def default_voice() -> str:
    configured = os.getenv("IACHAT_TTS_VOICE", "").strip().lower()
    return configured if configured in VOICES else DEFAULT_VOICE


def voices_payload() -> list[dict]:
    return [
        {
            "id": voice_id,
            "name": info["name"],
            "gender": info["gender"],
            "accent": info["accent"],
            "label": info["name"] + " (" + info["gender"] + ", " + info["accent"] + ")",
        }
        for voice_id, info in VOICES.items()
    ]


class AudioStore:
    """Owner-scoped generated speech bytes in the chat's SQLite database."""

    def __init__(self, path: str = "iachat.db") -> None:
        self._lock = threading.Lock()
        self._db = sqlite3.connect(path, check_same_thread=False, timeout=15)
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS generated_audio ("
            "id TEXT PRIMARY KEY, owner TEXT NOT NULL, voice TEXT NOT NULL, "
            "mime TEXT NOT NULL, data BLOB NOT NULL, created_at INTEGER NOT NULL)"
        )
        self._db.execute(
            "CREATE INDEX IF NOT EXISTS generated_audio_owner "
            "ON generated_audio(owner, created_at)"
        )
        self._db.commit()

    def save(self, owner: str, voice: str, mime: str, data: bytes) -> str:
        audio_id = str(uuid.uuid4())
        with self._lock:
            self._db.execute(
                "INSERT INTO generated_audio "
                "(id, owner, voice, mime, data, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (audio_id, owner, voice[:40], mime, sqlite3.Binary(data), int(time.time())),
            )
            # Keep only the newest 200 audios per owner: bytes stay bounded.
            self._db.execute(
                "DELETE FROM generated_audio WHERE owner = ? AND id NOT IN ("
                "SELECT id FROM generated_audio WHERE owner = ? "
                "ORDER BY created_at DESC, rowid DESC LIMIT 200)",
                (owner, owner),
            )
            self._db.commit()
        return audio_id

    def get(self, owner: str, audio_id: str) -> dict | None:
        if not isinstance(audio_id, str) or len(audio_id) != 36:
            return None
        with self._lock:
            row = self._db.execute(
                "SELECT mime, data, voice FROM generated_audio WHERE id = ? AND owner = ?",
                (audio_id, owner),
            ).fetchone()
        if not row:
            return None
        return {"mime": row[0], "data": bytes(row[1]), "voice": row[2]}

    def delete_all(self, owner: str) -> int:
        with self._lock:
            cursor = self._db.execute("DELETE FROM generated_audio WHERE owner = ?", (owner,))
            self._db.commit()
        return int(cursor.rowcount)


# --- read-aloud intent ----------------------------------------------------

_STRONG_READ = re.compile(
    r"\b(?:lee(?:me|lo|la|los|las|selo|sela)?|leelo|leela|leal[oa]s?|"
    r"reproducime|reproducilo|reproduci)\b"
)
_SPEECH_COMMAND = re.compile(
    r"\b(?:deci(?:me|lo|la|melo|mela)?|dilo|dila)\b"
)
_AUDIO_TARGET = re.compile(
    r"\b(?:en\s+voz\s+alta|en\s+audio|a\s+audio|en\s+voz|a\s+voz|como\s+audio|"
    r"por\s+audio|aloud|out\s+loud|text\s+to\s+speech|a\s+mp3|en\s+mp3|to\s+speech)\b"
)
_ASK_READ = re.compile(
    r"\b(?:podes|podrias|puedes|puede|quiero|necesito|dale|por\s+favor|please|can\s+you|could\s+you)\b"
)
_READ_ANY = re.compile(
    r"\b(?:leer|decir|reproducir|pasar\s+a\s+audio|convertir\s+a\s+audio|leerlo|leerla)\b"
)
_MAKE_AUDIO = re.compile(
    r"\b(?:pasa\w*|converti\w*|convertir|genera\w*|generar|crea\w*|crear|hace\w*|hacer|"
    r"arma\w*|armar|produci\w*|producir|make|create|generate|turn|convert)\b"
    r"[^.\n]{0,40}\b(?:audio|voz|mp3|locucion|nota\s+de\s+voz|speech)\b"
)
_SAY_AUDIO = re.compile(
    r"\b(?:audio|mp3|speech)\b[^.\n]{0,30}\b(?:que\s+)?(?:diga|lea|contenga|say|says|reads?)\b"
)
_ENGLISH_READ = re.compile(
    r"^\s*(?:please\s+)?(?:can\s+you\s+|could\s+you\s+)?(?:read|say|speak)\b"
)
_EXPLANATION_START = re.compile(r"^\s*[¿]?\s*(?:como|que|how|what)\b")


def is_tts_request(text: str) -> bool:
    """True when the user explicitly asks IAchat to speak or make audio."""
    if not isinstance(text, str):
        return False
    value = " ".join(text.split())
    if not value or len(value) > 1500:
        return False
    folded = _fold(value)
    strong = bool(_STRONG_READ.search(folded))
    command = strong or bool(_SPEECH_COMMAND.search(folded))
    if _EXPLANATION_START.match(folded) and not command:
        return False
    if strong:
        return True
    if _MAKE_AUDIO.search(folded):
        return True
    if _AUDIO_TARGET.search(folded) and (
        command or (_ASK_READ.search(folded) and _READ_ANY.search(folded))
    ):
        return True
    if _SAY_AUDIO.search(folded):
        return True
    if _ENGLISH_READ.match(folded) and (
        _AUDIO_TARGET.search(folded) or re.search(r"\b(?:this|it)\b", folded)
    ):
        if _EXPLANATION_START.match(folded):
            return False
        return True
    return False


def voice_from_text(text: str) -> str | None:
    """Return the requested voice id from a read-aloud command, if any."""
    if not isinstance(text, str):
        return None
    folded = _fold(text)
    names = "|".join(sorted(VOICES, key=len, reverse=True))
    named = re.search(
        r"\b(?:voz|voice)\s+(?:de\s+|del\s+|of\s+)?(?:(?:la|el)\s+)?(" + names + r")\b",
        folded,
    )
    if named:
        return named.group(1)
    if re.search(
        r"\b(?:voz|voice)\s+(?:de\s+|of\s+)?(?:una\s+|a\s+)?"
        r"(?:mujer|femenina|feminina|chica|female|woman)\b",
        folded,
    ):
        return FEMALE_VOICE
    if re.search(
        r"\b(?:voz|voice)\s+(?:de\s+|of\s+)?(?:un\s+|a\s+)?"
        r"(?:hombre|masculina|masculino|varonil|grave|gruesa|male|man)\b",
        folded,
    ):
        return MALE_VOICE
    return None


# --- speech synthesis -----------------------------------------------------

def clean_speech_text(value: str) -> str:
    """Turn a Markdown answer into clean text for speech."""
    text = str(value or "")
    text = re.sub(r"```[\s\S]*?```", " ", text)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"[#*_`>|~]+", " ", text)
    text = re.sub(r"(?m)^\s*[-•]\s+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:MAX_TEXT_CHARS]


def _looks_mp3(raw: bytes) -> bool:
    return raw.startswith(b"ID3") or (
        len(raw) > 1 and raw[0] == 0xFF and (raw[1] & 0xE0) == 0xE0
    )


def split_chunks(text: str, limit: int = MAX_CHUNK_CHARS) -> list[str]:
    """Split long text at sentence boundaries; the provider caps ~2000 chars."""
    value = str(text or "").strip()
    if not value:
        return []
    if len(value) <= limit:
        return [value]
    pieces = re.split(r"(?<=[.!?…;:])\s+|\n+", value)
    chunks: list[str] = []
    current = ""
    for piece in pieces:
        piece = piece.strip()
        if not piece:
            continue
        while len(piece) > limit:
            cut = piece.rfind(" ", 0, limit)
            if cut < limit // 2:
                cut = limit
            head, piece = piece[:cut].strip(), piece[cut:].strip()
            if head:
                if current:
                    chunks.append(current)
                    current = ""
                chunks.append(head)
        if not piece:
            continue
        if not current:
            current = piece
        elif len(current) + 1 + len(piece) <= limit:
            current += " " + piece
        else:
            chunks.append(current)
            current = piece
    if current:
        chunks.append(current)
    return chunks


def synthesize(text: str, voice: str | None = None,
               timeout: float = REQUEST_TIMEOUT_S) -> tuple[bytes, str]:
    """Return ``(mp3_bytes, mime)`` or raise TtsError."""
    spoken = clean_speech_text(text)
    if not spoken:
        raise TtsError("empty_text")
    chosen = (voice or default_voice()).strip().lower()
    if chosen not in VOICES:
        raise TtsError("unknown_voice")
    target = cloudflare_ai_run_url(MODEL)
    if target is None:
        raise TtsError("tts_not_configured")
    url, token = target
    audio = bytearray()
    for chunk in split_chunks(spoken):
        try:
            response = httpx.post(
                url,
                headers={"Authorization": "Bearer " + token},
                json={"text": chunk, "speaker": chosen, "encoding": "mp3"},
                timeout=timeout,
            )
        except Exception as exc:
            raise TtsError("tts_unavailable") from exc
        if response.status_code != 200:
            status = response.status_code
            if status in (401, 403):
                raise TtsError("tts_not_authorized")
            if status == 429:
                raise TtsError("tts_rate_limited")
            if status == 413:
                raise TtsError("tts_text_too_long")
            raise TtsError("tts_http_%d" % status)
        data = response.content
        if not data or not _looks_mp3(data):
            raise TtsError("tts_invalid_audio")
        if len(audio) + len(data) > MAX_AUDIO_BYTES:
            raise TtsError("tts_too_long")
        audio.extend(data)
    if not audio:
        raise TtsError("tts_empty_audio")
    return bytes(audio), "audio/mpeg"


# --- chat source extraction -----------------------------------------------

_REFERENCE = re.compile(
    r"^\s*(?:esto|eso|aquello|lo\s+anterior|el\s+texto(?:\s+anterior)?|"
    r"la\s+respuesta(?:\s+anterior)?|tu\s+respuesta|lo\s+que\s+(?:dijiste|respondiste|escribiste)|"
    r"el\s+mensaje\s+anterior|la\s+ultima\s+respuesta|lo\s+ultimo|this|that|it)\s*$"
)
_TRAILING_TARGET = re.compile(
    r"\s+(?:en\s+voz\s+alta|en\s+audio|a\s+audio|en\s+voz|aloud|out\s+loud)\s*$"
)
_REFERENCE_HINT = re.compile(
    r"\b(?:tu\s+ultima\s+respuesta|la\s+ultima\s+respuesta|tu\s+respuesta|"
    r"respuesta\s+anterior|lo\s+que\s+(?:dijiste|respondiste|escribiste)|"
    r"el\s+mensaje\s+anterior|lo\s+anterior|lo\s+ultimo|el\s+texto\s+anterior|"
    r"your\s+(?:answer|response|last\s+message)|what\s+you\s+(?:said|wrote))\b"
)


def _strip_wrapping(value: str) -> str:
    return value.strip().strip('"').strip("'").strip("«»“”").strip()


def source_text_for_tts(text: str, history=()) -> str | None:
    """Return the text to speak for a read-aloud command, or None."""
    if not isinstance(text, str):
        return None
    value = " ".join(text.split())
    if not value:
        return None

    # 1. Explicit text after a colon: "generá un audio que diga: hola".
    if ":" in value:
        prefix, _, rest = value.partition(":")
        rest = _strip_wrapping(rest)
        if (rest and len(prefix) <= 240 and "://" not in (prefix + ":" + rest[:3])
                and is_tts_request(prefix + ":")):
            return rest[:MAX_TEXT_CHARS]

    # 2. Quoted text.
    candidates = []
    for pattern in (r'"([^"\n]{2,2000})"', r"“([^”\n]{2,2000})”",
                    r"«([^»\n]{2,2000})»"):
        candidates += re.findall(pattern, value)
    if candidates:
        return max(candidates, key=len).strip()[:MAX_TEXT_CHARS]

    # 3. Trailing text after the command: "leé en voz alta hola mundo". A
    # reference to a previous message ("tu última respuesta") skips this step.
    if not _REFERENCE_HINT.search(_fold(value)):
        match = re.match(
            r"(?i)^(?:por\s+favor\s+|dale\s+|che\s+)?(?:me\s+)?"
            r"(?:le[eé](?:me|lo|la)?|dec[ií](?:me|lo|la|melo|mela)?|dilo|dila|leelo|leela)\s+"
            r"(?:me\s+|el\s+texto\s+|esto\s+|eso\s+)?(?:en\s+voz\s+alta\s+|en\s+audio\s+|a\s+audio\s+)?(.+)$",
            value,
        )
        if not match:
            match = re.match(
                r"(?i)^(?:please\s+)?(?:read|say|speak)\s+(?:me\s+)?(.+?)(?:\s+(?:aloud|out\s+loud|in\s+audio))?$",
                value,
            )
        if match:
            rest = _strip_wrapping(match.group(1))
            rest = _TRAILING_TARGET.sub("", rest).strip()
            folded_rest = _fold(rest)
            if rest and not _REFERENCE.match(folded_rest) and not re.fullmatch(
                r"(?:en\s+voz\s+alta|en\s+audio|a\s+audio|aloud|out\s+loud)", folded_rest
            ):
                return rest[:MAX_TEXT_CHARS]

    # 4. Otherwise speak the most recent answer, or the last user text.
    for item in reversed(list(history or [])):
        if isinstance(item, dict) and item.get("role") == "assistant":
            content = str(item.get("content", "")).strip()
            if content:
                return content[:MAX_TEXT_CHARS]
    for item in reversed(list(history or [])):
        if isinstance(item, dict) and item.get("role") == "user":
            content = re.sub(r"\n\nAdjuntos: [^\n]*$", "", str(item.get("content", ""))).strip()
            if content:
                return content[:MAX_TEXT_CHARS]
    return None


def tts_answer(audio_id: str | None, voice: str) -> str:
    """Markdown answer for an explicit read-aloud request."""
    if not audio_id:
        return (
            "No pude generar el audio ahora: el servicio de voz no respondió o no "
            "está configurado. Probá de nuevo en un minuto."
        )
    info = VOICES.get(voice) or VOICES[DEFAULT_VOICE]
    label = info["name"] + " (" + info["gender"] + ", " + info["accent"] + ")"
    return (
        "Listo: generé el audio con la voz de **" + label + "**.\n\n"
        "[Reproducir audio](/api/audio/" + audio_id + ")\n\n"
        "[Descargar MP3](/api/audio/" + audio_id + "?download=1)"
    )
