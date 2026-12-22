"""Transcribe audio attachments (voice notes and audio files) with Groq Whisper.

The audio bytes are sent to Groq's free transcription endpoint with the
``GROQ_API_KEY`` already provisioned for the Router. Nothing is stored: the
transcript joins the turn as attachment data, like any other document. When
the provider is missing or fails, the answer says so instead of inventing a
transcript.
"""
from __future__ import annotations

import base64
import binascii
import logging
import os
from pathlib import PurePath

import httpx

logger = logging.getLogger("iachat.audio")

MAX_AUDIO_BYTES = 8_000_000
MAX_AUDIO_BASE64_CHARS = 11_000_000
REQUEST_TIMEOUT_S = 90.0
MAX_TRANSCRIPT_CHARS = 12_000
GROQ_TRANSCRIPTION_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
DEFAULT_MODEL = "whisper-large-v3-turbo"
FALLBACK_MODEL = "whisper-large-v3"


class AudioError(ValueError):
    """Invalid audio attachment; the message is a short code only."""


class AudioTranscriptionError(RuntimeError):
    """Safe, short error code; it never contains audio bytes or credentials."""


def _looks_mp3(raw: bytes) -> bool:
    return raw.startswith(b"ID3") or (len(raw) > 1 and raw[0] == 0xFF and (raw[1] & 0xE0) == 0xE0)


_FORMATS = {
    "ogg": ("audio/ogg", lambda b: b.startswith(b"OggS")),
    "oga": ("audio/ogg", lambda b: b.startswith(b"OggS")),
    "opus": ("audio/ogg", lambda b: b.startswith(b"OggS")),
    "mp3": ("audio/mpeg", _looks_mp3),
    "mpeg": ("audio/mpeg", _looks_mp3),
    "mpga": ("audio/mpeg", _looks_mp3),
    "m4a": ("audio/mp4", lambda b: b[4:8] == b"ftyp"),
    "mp4": ("audio/mp4", lambda b: b[4:8] == b"ftyp"),
    "wav": ("audio/wav", lambda b: b[:4] == b"RIFF" and b[8:12] == b"WAVE"),
    "webm": ("audio/webm", lambda b: b.startswith(b"\x1a\x45\xdf\xa3")),
    "flac": ("audio/flac", lambda b: b.startswith(b"fLaC")),
}
AUDIO_EXTENSIONS = frozenset(_FORMATS)


def extract_audio(attachments) -> tuple[list[tuple[str, bytes, str]], list[str]]:
    """Validate audio attachments and return ephemeral ``(name, bytes, mime)``."""
    if len(attachments) > 3:
        raise AudioError("too_many_audio_attachments")
    items = []
    names = []
    for item in attachments:
        name = PurePath(item.name.replace("\\", "/")).name[:180]
        ext = name.lower().rsplit(".", 1)[-1]
        if ext not in _FORMATS:
            raise AudioError("unsupported_audio_type")
        if len(item.content_base64) > MAX_AUDIO_BASE64_CHARS:
            raise AudioError("audio_too_large")
        try:
            raw = base64.b64decode(item.content_base64, validate=True)
        except (ValueError, binascii.Error):
            raise AudioError("invalid_audio_encoding")
        if not raw:
            raise AudioError("audio_empty")
        if len(raw) > MAX_AUDIO_BYTES:
            raise AudioError("audio_too_large")
        mime, signature_ok = _FORMATS[ext]
        if not signature_ok(raw):
            raise AudioError("audio_signature_invalid")
        items.append((name, raw, mime))
        names.append(name)
    return items, names


def _api_key() -> str:
    return (os.getenv("GROQ_API_KEY", "").strip()
            or os.getenv("GROQ_TRANSCRIPTION_API_KEY", "").strip())


def transcribe_audio(raw: bytes, filename: str, mime: str,
                     timeout: float = REQUEST_TIMEOUT_S) -> str:
    """Return the transcript text or raise AudioTranscriptionError."""
    key = _api_key()
    if not key:
        raise AudioTranscriptionError("transcription_not_configured")
    configured = os.getenv("GROQ_TRANSCRIPTION_MODEL", "").strip()
    models = [configured or DEFAULT_MODEL]
    if FALLBACK_MODEL not in models:
        models.append(FALLBACK_MODEL)
    last_status = None
    for model in models:
        try:
            response = httpx.post(
                GROQ_TRANSCRIPTION_URL,
                headers={"Authorization": "Bearer " + key},
                files={"file": (filename, raw, mime)},
                data={"model": model, "response_format": "json", "temperature": "0"},
                timeout=timeout,
            )
        except Exception:
            raise AudioTranscriptionError("transcription_unavailable")
        last_status = response.status_code
        if response.status_code == 200:
            try:
                payload = response.json()
                text = payload.get("text") if isinstance(payload, dict) else None
            except ValueError:
                text = None
            text = " ".join(str(text or "").split())
            if not text:
                raise AudioTranscriptionError("transcription_empty")
            return text[:MAX_TRANSCRIPT_CHARS]
        body = response.text[:500].lower() if hasattr(response, "text") else ""
        # A retired or unavailable model ID is the only reason to retry.
        if response.status_code in (400, 404) and ("model" in body or response.status_code == 404):
            continue
        break
    if last_status in (401, 403):
        raise AudioTranscriptionError("transcription_not_authorized")
    if last_status == 429:
        raise AudioTranscriptionError("transcription_rate_limited")
    if last_status == 413:
        raise AudioTranscriptionError("audio_too_large")
    raise AudioTranscriptionError("transcription_http_%s" % last_status)


def audio_transcript_answer(sections: list[tuple[str, str]], failed: list[str]) -> str:
    """Markdown answer for an audio-only message: the transcript itself."""
    parts = []
    if not sections:
        return (
            "No pude transcribir el audio ahora: el servicio de transcripción "
            "no respondió o no está configurado. Probá de nuevo en un minuto."
        )
    for name, text in sections:
        parts.append("**" + name + "**\n\n" + text)
    if failed:
        parts.append("No pude transcribir: " + ", ".join(failed) + ".")
    return "\n\n".join(parts)
