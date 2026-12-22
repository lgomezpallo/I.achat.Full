"""Generate images on request with a free third-party provider.

Pollinations (classic endpoint) works without an account or key, so image
generation is available out of the box. If Cloudflare Workers AI credentials
are present in the environment, that provider is tried first and Pollinations
is the fallback.

Only an explicit image-creation request reaches this module. Images are kept
in the same SQLite database as the chat and served only to their owner.
"""
from __future__ import annotations

import base64
import logging
import os
import re
import secrets
import sqlite3
import threading
import time
import uuid
from urllib.parse import quote

import httpx

logger = logging.getLogger("iachat.image")

MAX_PROMPT_CHARS = 500
MAX_IMAGE_BYTES = 12_000_000
REQUEST_TIMEOUT_S = 75.0

_IMAGE_NOUN = (
    r"(?:imagen|im[aá]genes?|foto(?:graf[ií]a)?|ilustraci[oó]n|dibujo|"
    r"logo(?:tipo)?|avatar|p[oó]ster|afiche|wallpaper|fondo\s+de\s+pantalla|"
    r"[ií]cono|banner|caricatura|retrato|pintura|mural)"
)
# Stems cover both "generá/genera/generame" and "podés generar".
_CREATE_VERB = (
    r"(?:gener\w*|cre\w*|hac\w*|dibuj\w*|ilustr\w*|pint\w*|dise[ñn]\w*|"
    r"mostr\w*|dame|quiero|necesito|ped[ií]\w*|encarg\w*)"
)
_DRAW_VERB = r"(?:dibuj\w*|ilustr\w*|pint\w*|esboz\w*|traz\w*)"
_NOUN_VERB = re.compile(
    r"(?<!\w)" + _CREATE_VERB + r"(?:\s+\S+){0,2}?\s+" + _IMAGE_NOUN + r"\b",
    re.IGNORECASE,
)
_NOUN_PHRASE = re.compile(
    r"^\s*(?:una?\s+)?" + _IMAGE_NOUN
    + r"\s+(?:de|del|con|sobre|mostrando|para)\s+\S",
    re.IGNORECASE,
)
_DRAW_START = re.compile(
    r"^\s*(?:por\s+favor\s+|che\s+|dale\s+)?(?:me\s+)?" + _DRAW_VERB
    + r"(?:\s+me)?\s+(.+)$",
    re.IGNORECASE,
)
_ENGLISH_NOUN = (
    r"(?:image|picture|photo(?:graph)?|illustration|drawing|painting|logo|"
    r"poster|avatar|wallpaper|icon|banner)"
)
_ENGLISH_NOUN_VERB = re.compile(
    r"(?<!\w)(?:generat\w*|creat\w*|mak\w*|draw\w*|paint\w*|render\w*|"
    r"design\w*|show\w*)(?:\s+\S+){0,2}?\s+" + _ENGLISH_NOUN + r"\b",
    re.IGNORECASE,
)
_ENGLISH_DRAW_START = re.compile(
    r"^\s*(?:please\s+)?(?:draw|paint|sketch|illustrate)(?:\s+me)?\s+(.+)$",
    re.IGNORECASE,
)
_CONNECTORS = (
    r"(?:de|del|que\s+muestre|que\s+muestra|mostrando|sobre|con|para)"
)
_ENGLISH_CONNECTORS = r"(?:of|with|showing|about|for|depicting)"
_QUESTION_START = re.compile(
    r"^\s*¿?\s*(?:c[oó]mo|qu[eé]|cu[aá]l(?:es)?|cu[aá]ndo|d[oó]nde|"
    r"por\s+qu[eé]|para\s+qu[eé]|qui[eé]n|cu[aá]nt[oa]s?|hay|existe|"
    r"how|what|when|where|why|who|which)\b",
    re.IGNORECASE,
)
_POLITE_REQUEST = re.compile(
    r"(?<!\w)(?:pod[eé]s|podr[ií]as|me\s+(?:gener\w*|cre\w*|hac\w*|"
    r"dibuj\w*|mostr\w*|ilustr\w*|pint\w*))",
    re.IGNORECASE,
)
_EXPLANATION = re.compile(
    r"(?i)\b(?:c[oó]mo|qu[eé])\s+(?:se\s+(?:genera|crea|hace|dibuja|usa)|"
    r"puedo\s+(?:generar|crear|hacer|dibujar)|"
    r"puede\s+(?:generar|crear|hacer)|hacer\s+para\s+|"
    r"generar\s+(?:im[aá]genes|una)|crear\s+(?:im[aá]genes|una)|dibujar\s+(?:en|con))"
    r"|\bhow\s+(?:to|do\s+you|can\s+i)\s+(?:generate|create|make|draw)"
)



class ImageGenerationError(RuntimeError):
    """Safe, short error code; it never contains prompts or credentials."""


class ImageStore:
    """Owner-scoped image bytes in the chat's SQLite database."""

    def __init__(self, path: str = "iachat.db") -> None:
        self._lock = threading.Lock()
        self._db = sqlite3.connect(path, check_same_thread=False, timeout=15)
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS generated_images ("
            "id TEXT PRIMARY KEY, owner TEXT NOT NULL, prompt TEXT NOT NULL, "
            "provider TEXT NOT NULL, mime TEXT NOT NULL, data BLOB NOT NULL, "
            "created_at INTEGER NOT NULL)"
        )
        self._db.execute(
            "CREATE INDEX IF NOT EXISTS generated_images_owner "
            "ON generated_images(owner, created_at)"
        )
        self._db.commit()

    def save(self, owner: str, prompt: str, provider: str, mime: str,
             data: bytes) -> str:
        image_id = str(uuid.uuid4())
        with self._lock:
            self._db.execute(
                "INSERT INTO generated_images "
                "(id, owner, prompt, provider, mime, data, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (image_id, owner, prompt[:MAX_PROMPT_CHARS], provider, mime,
                 sqlite3.Binary(data), int(time.time())),
            )
            # Keep only the newest 500 images per owner: bytes stay bounded.
            self._db.execute(
                "DELETE FROM generated_images WHERE owner = ? AND id NOT IN ("
                "SELECT id FROM generated_images WHERE owner = ? "
                "ORDER BY created_at DESC, rowid DESC LIMIT 500)",
                (owner, owner),
            )
            self._db.commit()
        return image_id

    def get(self, owner: str, image_id: str) -> dict | None:
        if not isinstance(image_id, str) or len(image_id) != 36:
            return None
        with self._lock:
            row = self._db.execute(
                "SELECT mime, data, prompt, provider FROM generated_images "
                "WHERE id = ? AND owner = ?",
                (image_id, owner),
            ).fetchone()
        if not row:
            return None
        return {"mime": row[0], "data": bytes(row[1]), "prompt": row[2],
                "provider": row[3]}


def is_image_request(text: str) -> bool:
    """True when the user asks to create a picture, not to analyze or find one."""
    if not isinstance(text, str):
        return False
    value = " ".join(text.split())
    if not value or len(value) > 2000:
        return False
    if _DRAW_START.match(value) or _ENGLISH_DRAW_START.match(value):
        return True
    # Questions such as "¿cómo puedo generar imágenes?" ask for an explanation.
    if _QUESTION_START.match(value) and not _POLITE_REQUEST.search(value):
        return False
    if _EXPLANATION.search(value):
        return False
    if _NOUN_VERB.search(value) or _ENGLISH_NOUN_VERB.search(value):
        return True
    # A bare "una imagen de un gato" is a request, but a question is not.
    if "?" not in value and "¿" not in value and _NOUN_PHRASE.match(value):
        return True
    return False


def _clean_prompt(value: str) -> str | None:
    value = re.sub(r"^[\s,;:.\-]+", "", value)
    value = re.sub(r"(?i)[\s,]+(?:por\s+favor|gracias|please)\s*[.!?]*\s*$", "", value)
    value = re.sub(r"(?i)^(?:por\s+favor|please)[\s,]+", "", value)
    value = value.strip().strip('"').strip("'").strip()
    value = value.rstrip(" .!?¡¿")
    if len(value) < 2 or len(value) > MAX_PROMPT_CHARS:
        return None
    if value.casefold() in {
        "algo", "una imagen", "una foto", "imagen", "foto", "un dibujo",
        "un logo", "una ilustración", "una ilustracion",
    }:
        return None
    return value


def image_request_prompt(text: str) -> str | None:
    """Return the visual prompt for an explicit creation request, or None."""
    if not is_image_request(text):
        return None
    value = " ".join(text.split())

    # "dibujá un gato" / "draw a cat": the verb is the request, the rest is the prompt.
    direct = _DRAW_START.match(value) or _ENGLISH_DRAW_START.match(value)
    if direct:
        rest = direct.group(1).strip()
        # "dibujá una imagen de un gato" -> "un gato"
        stripped = re.sub(
            r"^(?:una?|the|an?|el|la)\s+" + _IMAGE_NOUN
            + r"\b(?:\s+\S+){0,3}?\s+" + _CONNECTORS + r"\s+",
            "", rest, count=1, flags=re.IGNORECASE,
        )
        return _clean_prompt(stripped)

    # English request: keep what follows the noun connector.
    if _ENGLISH_NOUN_VERB.search(value):
        match = re.search(
            r"\b" + _ENGLISH_NOUN + r"\b(?:\s+\S+){0,3}?\s+"
            + _ENGLISH_CONNECTORS + r"\s+(.+)$",
            value, flags=re.IGNORECASE,
        )
        if match:
            return _clean_prompt(match.group(1))
        return None

    # Spanish request: drop everything up to the noun connector.
    match = re.search(
        r"\b" + _IMAGE_NOUN + r"\b(?:\s+\S+){0,3}?\s+"
        + _CONNECTORS + r"\s+(.+)$",
        value, flags=re.IGNORECASE,
    )
    if match:
        return _clean_prompt(match.group(1))
    return None


def _valid_image(data: bytes) -> str | None:
    if not data or len(data) > MAX_IMAGE_BYTES:
        return None
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def cloudflare_ai_run_url(model: str) -> tuple[str, str] | None:
    """Return ``(run_url, token)`` for one Workers AI model, or None."""
    token = (os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
             or os.getenv("WORKERS_AI_API", "").strip())
    account = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
    base = os.getenv("CLOUDFLARE_WORKERS_AI_BASE_URL", "").strip().rstrip("/")
    if not account and base:
        match = re.search(r"/accounts/([A-Za-z0-9_-]+)/ai$", base)
        if match:
            account = match.group(1)
    if not token or (not account and not base):
        return None
    if base:
        return base + "/run/" + model, token
    return ("https://api.cloudflare.com/client/v4/accounts/"
            + account + "/ai/run/" + model), token


def _cloudflare_target() -> tuple[str, str] | None:
    return cloudflare_ai_run_url("@cf/black-forest-labs/flux-1-schnell")


def _cloudflare_image(prompt: str, timeout: float) -> tuple[bytes, str]:
    target = _cloudflare_target()
    if target is None:
        raise ImageGenerationError("image_provider_not_configured")
    url, token = target
    response = httpx.post(
        url,
        headers={"Authorization": "Bearer " + token},
        json={"prompt": prompt},
        timeout=timeout,
    )
    if response.status_code != 200:
        raise ImageGenerationError("image_provider_http_%d" % response.status_code)
    content_type = response.headers.get("content-type", "")
    data = response.content
    if "application/json" in content_type:
        # Some Workers AI responses wrap a base64 image in JSON.
        try:
            payload = response.json()
            encoded = (payload.get("result") or {}).get("image")
            if not encoded:
                encoded = payload.get("image")
            data = base64.b64decode(encoded) if isinstance(encoded, str) else b""
        except (ValueError, TypeError, AttributeError):
            data = b""
    mime = _valid_image(data)
    if not mime:
        raise ImageGenerationError("image_provider_invalid_image")
    return data, mime


def _pollinations_image(prompt: str, timeout: float) -> tuple[bytes, str]:
    url = "https://image.pollinations.ai/prompt/" + quote(prompt, safe="")
    response = httpx.get(
        url,
        params={
            "width": 768,
            "height": 768,
            "nologo": "true",
            "model": "flux",
            "seed": secrets.randbelow(1_000_000),
        },
        timeout=timeout,
        follow_redirects=True,
    )
    if response.status_code != 200:
        raise ImageGenerationError("image_provider_http_%d" % response.status_code)
    data = response.content
    mime = _valid_image(data)
    if not mime:
        raise ImageGenerationError("image_provider_invalid_image")
    return data, mime


def generate_image(prompt: str, timeout: float = REQUEST_TIMEOUT_S
                   ) -> tuple[bytes, str, str]:
    """Return ``(bytes, mime, provider)`` or raise ImageGenerationError."""
    prompt = " ".join(str(prompt or "").split())[:MAX_PROMPT_CHARS]
    if len(prompt) < 2:
        raise ImageGenerationError("image_prompt_empty")
    if _cloudflare_target() is not None:
        try:
            data, mime = _cloudflare_image(prompt, timeout)
            return data, mime, "cloudflare"
        except Exception:
            # Never log the prompt or credentials: only the provider name.
            logger.warning("IACHAT_IMAGE_PROVIDER_FAILED provider=cloudflare")
    try:
        data, mime = _pollinations_image(prompt, timeout)
        return data, mime, "pollinations"
    except Exception:
        logger.warning("IACHAT_IMAGE_PROVIDER_FAILED provider=pollinations")
    raise ImageGenerationError("image_provider_unavailable")


def generated_image_answer(image_id: str | None, prompt: str) -> str:
    """Markdown answer for the chat; the image is rendered inline."""
    if not image_id:
        return (
            "No pude generar la imagen ahora: el servicio gratuito no respondió "
            "o está saturado. Probá de nuevo en un minuto."
        )
    alt = re.sub(r"[\[\]\r\n]+", " ", prompt).strip()[:120] or "Imagen generada"
    return (
        "![ " + alt + " ](/api/images/" + image_id + ")\n\n"
        "Listo: generé esta imagen de **" + prompt + "**. "
        "[Descargar imagen](/api/images/" + image_id + "?download=1)"
    )
