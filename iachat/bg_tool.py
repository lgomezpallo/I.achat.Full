"""Remove the background from attached photos locally with U2Netp (ONNX).

The model is small (about 4.5 MB) and runs on the VM's CPU without external
services or keys. It is downloaded once to the models directory. The result
is a transparent PNG stored per owner like any other generated image. When
the engine or model is missing, the answer says so instead of failing.
"""
from __future__ import annotations

import io
import logging
import os
import re
import threading
import unicodedata
import urllib.request
from pathlib import Path

from PIL import Image, ImageOps

logger = logging.getLogger("iachat.bg")

MODEL_URL = "https://github.com/danielgatis/rembg/releases/download/v0.0.0/u2netp.onnx"
MODEL_FILENAME = "u2netp.onnx"
MODEL_MIN_BYTES = 4_000_000
MODEL_MAX_BYTES = 250_000_000
MODEL_DOWNLOAD_TIMEOUT_S = 120.0
INPUT_SIZE = 320
MAX_SIDE = 1600
MAX_IMAGES = 3
MAX_IMAGE_BYTES = 2_000_000
MAX_OUTPUT_BYTES = 12_000_000

_TRIGGERS = re.compile(
    r"(?:"
    r"\b(?:quit\w*|sac\w*|elimin\w*|remov\w*|remuev\w*|borr\w*|limpi\w*|"
    r"recort\w*|separ\w*|afloj\w*)\b[^.\n]{0,35}\b(?:fondo|background)\b"
    r"|\b(?:fondo|background)\b[^.\n]{0,25}\b(?:transparente|transparent|sin\s+fondo|blanco)\b"
    r"|\b(?:png|imagen|foto)\s+sin\s+fondo\b"
    r"|\bsin\s+fondo\b"
    r"|\bremove\s+(?:the\s+)?background\b"
    r"|\bbackground\s+remov\w*\b"
    r"|\btransparent\s+(?:png|background)\b"
    r"|\bcut\s+out\b"
    r"|\b(?:isolate|extract)\s+the\s+(?:subject|object)\b"
    r")"
)
_EXPLANATION_START = re.compile(r"^\s*[¿]?\s*(?:como|que|how|what)\b")
_POLITE_REQUEST = re.compile(r"\b(?:por\s+favor|podes|podrias|quiero|necesito|me\s+ayudas)\b")


class BgError(RuntimeError):
    """Safe, short error code; it never contains image bytes or paths."""


def _fold(value: str) -> str:
    text = unicodedata.normalize("NFD", str(value or ""))
    return "".join(ch for ch in text if unicodedata.category(ch) != "Mn").lower()


def is_bg_request(text: str) -> bool:
    """True when the user explicitly asks to remove a photo's background."""
    if not isinstance(text, str):
        return False
    value = " ".join(text.split())
    if not value or len(value) > 800:
        return False
    folded = _fold(value)
    if _EXPLANATION_START.match(folded) and not _POLITE_REQUEST.search(folded):
        return False
    return bool(_TRIGGERS.search(folded))


def _model_dir() -> Path:
    configured = (os.getenv("IACHAT_BG_MODEL_DIR", "").strip()
                  or os.getenv("IACHAT_MODELS_DIR", "").strip())
    if configured:
        return Path(configured).expanduser()
    return Path.home() / ".cache" / "iachat"


def model_path() -> Path:
    return _model_dir() / MODEL_FILENAME


_model_lock = threading.Lock()


def ensure_model(timeout: float = MODEL_DOWNLOAD_TIMEOUT_S) -> Path:
    """Download the ONNX model once; raise BgError('bg_model_unavailable')."""
    path = model_path()
    if path.is_file() and path.stat().st_size >= MODEL_MIN_BYTES:
        return path
    with _model_lock:
        if path.is_file() and path.stat().st_size >= MODEL_MIN_BYTES:
            return path
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
        except Exception as exc:
            raise BgError("bg_model_unavailable") from exc
        temporary = path.with_name(path.name + ".download")
        try:
            request = urllib.request.Request(
                MODEL_URL,
                headers={"User-Agent": "IAchat/1.0 (+https://ia-chat.duckdns.org)"},
            )
            total = 0
            with urllib.request.urlopen(request, timeout=timeout) as response:
                with open(temporary, "wb") as handle:
                    while True:
                        chunk = response.read(1 << 16)
                        if not chunk:
                            break
                        total += len(chunk)
                        if total > MODEL_MAX_BYTES:
                            raise BgError("bg_model_unavailable")
                        handle.write(chunk)
            if total < MODEL_MIN_BYTES:
                raise BgError("bg_model_unavailable")
            os.replace(temporary, path)
        except BgError:
            try:
                temporary.unlink()
            except OSError:
                pass
            raise
        except Exception as exc:
            try:
                temporary.unlink()
            except OSError:
                pass
            raise BgError("bg_model_unavailable") from exc
    return path


_SESSION = None
_session_lock = threading.Lock()


def _load_session():
    global _SESSION
    with _session_lock:
        if _SESSION is None:
            path = ensure_model()
            try:
                import onnxruntime
                options = onnxruntime.SessionOptions()
                options.intra_op_num_threads = 1
                options.inter_op_num_threads = 1
                _SESSION = onnxruntime.InferenceSession(
                    str(path), sess_options=options,
                    providers=["CPUExecutionProvider"],
                )
            except BgError:
                raise
            except Exception as exc:
                raise BgError("bg_engine_unavailable") from exc
    return _SESSION


def _session():
    return _SESSION if _SESSION is not None else _load_session()


def _mask(image: Image.Image) -> Image.Image:
    """Predict the foreground alpha for an RGB image."""
    import numpy as np

    session = _session()
    prepared = image.convert("RGB").resize((INPUT_SIZE, INPUT_SIZE), Image.BILINEAR)
    data = np.asarray(prepared, dtype=np.float32) / 255.0
    mean = np.asarray([0.485, 0.456, 0.406], dtype=np.float32)
    std = np.asarray([0.229, 0.224, 0.225], dtype=np.float32)
    data = (data - mean) / std
    tensor = np.ascontiguousarray(data.transpose(2, 0, 1)[None, ...])
    input_name = session.get_inputs()[0].name
    outputs = session.run(None, {input_name: tensor})
    prediction = np.asarray(outputs[0][0][0], dtype=np.float32)
    low, high = float(prediction.min()), float(prediction.max())
    prediction = (prediction - low) / (high - low + 1e-8)
    prediction = np.clip(prediction, 0.0, 1.0)
    mask = Image.fromarray((prediction * 255.0).astype("uint8"), mode="L")
    return mask.resize(image.size, Image.LANCZOS)


def remove_background(raw: bytes) -> bytes:
    """Return a transparent PNG with the main subject, or raise BgError."""
    if not isinstance(raw, (bytes, bytearray)) or not raw:
        raise BgError("image_unreadable")
    if len(raw) > MAX_IMAGE_BYTES:
        raise BgError("image_too_large")
    try:
        with Image.open(io.BytesIO(raw)) as source:
            image = ImageOps.exif_transpose(source).convert("RGB")
    except Exception as exc:
        raise BgError("image_unreadable") from exc
    if max(image.size) > MAX_SIDE:
        image.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
    try:
        alpha = _mask(image)
    except BgError:
        raise
    except Exception as exc:
        logger.warning("IACHAT_BG_MASK_FAILED")
        raise BgError("bg_failed") from exc
    result = image.convert("RGBA")
    result.putalpha(alpha)
    out = io.BytesIO()
    result.save(out, format="PNG", optimize=True)
    data = out.getvalue()
    if len(data) > MAX_OUTPUT_BYTES:
        raise BgError("bg_output_too_large")
    return data


def bg_answer(results: list[tuple[str, str]], failed: list[str] | None = None,
              unavailable: bool = False, skipped: list[str] | None = None) -> str:
    """Markdown answer with one transparent PNG per processed image."""
    failed = failed or []
    skipped = skipped or []
    if not results:
        if unavailable:
            return (
                "El motor de recorte no está disponible en el servidor ahora; "
                "probá de nuevo en un minuto."
            )
        if failed:
            return (
                "No pude quitar el fondo de: " + ", ".join(failed)
                + ". Probá con una imagen JPG, PNG o WebP de hasta 2 MB."
            )
        return "No recibí ninguna imagen para quitar el fondo."
    parts = []
    for name, image_id in results:
        alt = re.sub(r"[\[\]\r\n]+", " ", name).strip()[:80] or "Imagen sin fondo"
        parts.append(
            "**" + name + "**\n\n"
            "![ " + alt + " sin fondo ](/api/images/" + image_id + ")\n\n"
            "[Descargar PNG transparente](/api/images/" + image_id + "?download=1)"
        )
    if failed:
        parts.append("No pude quitar el fondo de: " + ", ".join(failed) + ".")
    if skipped:
        parts.append(
            "No procesé " + ", ".join(skipped) + ": el máximo es "
            + str(MAX_IMAGES) + " imágenes por mensaje."
        )
    return "\n\n".join(parts)
