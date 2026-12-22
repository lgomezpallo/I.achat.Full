"""Local OCR for attached photos and scanned PDFs with Tesseract.

Explicit requests such as "pasá a texto esta foto" return the exact text
read from the attachment instead of asking a text model to rewrite it.
Scanned PDFs without a text layer use the same local engine. No bytes leave
the server; when the engine is missing the answer says so.
"""
from __future__ import annotations

import base64
import binascii
import io
import logging
import os
import re
import shutil
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path, PurePath

logger = logging.getLogger("iachat.ocr")

OCR_TIMEOUT_S = 45.0
OCR_PAGE_LIMIT = 8
OCR_PDF_DPI = 180
OCR_IMAGE_MAX_SIDE = 2400
MAX_OCR_CHARS = 18_000

_OCR_TRIGGERS = re.compile(
    r"(?i)(?:"
    r"\bocr\b"
    r"|\btranscrib\w*"
    r"|\b(?:pasa\w*|pasalo|pasame|pasá|pasalo)\b[^.\n]{0,30}\ba\s+texto\b"
    r"|\b(?:extra\w*|sac\w*|obten\w*|consegu\w*)\b[^.\n]{0,30}\btexto\b"
    r"|\ble\w*\b[^.\n]{0,30}\btexto\b"
    r"|\breconoc\w*\b[^.\n]{0,30}\btexto\b"
    r"|\b(?:qu[eé]|que)\s+dice\w*\b[^.\n]{0,30}\b(?:cartel|letrero|etiqueta|ticket|recibo|documento|p[aá]gina|pdf|calcoman[ií]a)\b"
    r"|\bextract\s+(?:the\s+)?text\b"
    r"|\bread\s+(?:the\s+)?text\b"
    r"|\btext\s+from\s+(?:the\s+|this\s+)?(?:image|photo|picture|document|pdf|screenshot)\b"
    r"|\bwhat\s+does\s+(?:this|the)\s+(?:sign|label|document|page|pdf|ticket)\s+say\b"
    r")"
)


class OcrError(RuntimeError):
    """Safe, short error code; it never contains image bytes or paths."""


def is_ocr_request(text: str) -> bool:
    """True when the user explicitly asks to extract text from an attachment."""
    if not isinstance(text, str):
        return False
    value = " ".join(text.split())
    if not value or len(value) > 1000:
        return False
    return bool(_OCR_TRIGGERS.search(value))


def image_bytes(attachment) -> tuple[str, bytes]:
    """Return the validated attachment's safe name and decoded bytes."""
    name = PurePath(str(attachment.name).replace("\\", "/")).name[:180]
    try:
        raw = base64.b64decode(attachment.content_base64, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise OcrError("image_unreadable") from exc
    if not raw:
        raise OcrError("image_unreadable")
    return name, raw


def _require_tesseract() -> str:
    binary = shutil.which("tesseract")
    if not binary:
        raise OcrError("ocr_engine_unavailable")
    return binary


@lru_cache(maxsize=1)
def _tesseract_languages() -> str:
    binary = shutil.which("tesseract")
    if not binary:
        return "eng"
    try:
        proc = subprocess.run(
            [binary, "--list-langs"], capture_output=True, text=True, timeout=15,
        )
    except Exception:
        return "eng"
    available = {line.strip() for line in proc.stdout.splitlines()[1:]}
    available |= {line.strip() for line in proc.stderr.splitlines()[1:]}
    chosen = [lang for lang in ("spa", "eng") if lang in available]
    return "+".join(chosen) if chosen else "eng"


def _clean(text: str) -> str:
    lines = [line.rstrip() for line in str(text or "").replace("\r", "").split("\n")]
    cleaned = "\n".join(lines).strip()
    return re.sub(r"\n{3,}", "\n\n", cleaned)


def _normalize_image(raw: bytes) -> bytes:
    """Apply EXIF rotation, flatten transparency and bound the side length."""
    try:
        from PIL import Image, ImageOps
        with Image.open(io.BytesIO(raw)) as img:
            img = ImageOps.exif_transpose(img)
            if img.mode in ("RGBA", "LA", "P"):
                rgba = img.convert("RGBA")
                background = Image.new("RGB", rgba.size, (255, 255, 255))
                background.paste(rgba, mask=rgba.split()[-1])
                img = background
            elif img.mode not in ("RGB", "L"):
                img = img.convert("RGB")
            img.thumbnail((OCR_IMAGE_MAX_SIDE, OCR_IMAGE_MAX_SIDE))
            out = io.BytesIO()
            img.save(out, format="PNG")
            return out.getvalue()
    except Exception as exc:
        raise OcrError("image_unreadable") from exc


def _run_tesseract(binary: str, image_path: Path) -> str:
    languages = _tesseract_languages()
    command = [binary, str(image_path), "stdout", "--psm", "3"]
    if languages:
        command += ["-l", languages]
    try:
        proc = subprocess.run(
            command, capture_output=True, text=True, timeout=OCR_TIMEOUT_S,
            env={**os.environ, "OMP_THREAD_LIMIT": "1"},
        )
    except subprocess.TimeoutExpired as exc:
        raise OcrError("ocr_timeout") from exc
    except Exception as exc:
        raise OcrError("ocr_failed") from exc
    if proc.returncode != 0:
        raise OcrError("ocr_failed")
    return _clean(proc.stdout)


def ocr_image(raw: bytes) -> str:
    """Read the text in one image; returns '' when there is no visible text."""
    binary = _require_tesseract()
    data = _normalize_image(raw)
    with tempfile.TemporaryDirectory(prefix="iachat-ocr-") as tmp:
        path = Path(tmp) / "image.png"
        path.write_bytes(data)
        text = _run_tesseract(binary, path)
    return text[:MAX_OCR_CHARS]


def _page_number(path: Path) -> int:
    match = re.search(r"(\d+)$", path.stem)
    return int(match.group(1)) if match else 0


def ocr_pdf(raw: bytes, max_pages: int = OCR_PAGE_LIMIT) -> str:
    """Rasterize a scanned PDF locally and read up to ``max_pages`` pages."""
    binary = _require_tesseract()
    pdftoppm = shutil.which("pdftoppm")
    if not pdftoppm:
        raise OcrError("ocr_engine_unavailable")
    with tempfile.TemporaryDirectory(prefix="iachat-ocr-") as tmp:
        pdf_path = Path(tmp) / "document.pdf"
        pdf_path.write_bytes(raw)
        prefix = Path(tmp) / "page"
        try:
            proc = subprocess.run(
                [pdftoppm, "-r", str(OCR_PDF_DPI), "-png", "-f", "1",
                 "-l", str(max_pages), str(pdf_path), str(prefix)],
                capture_output=True, timeout=OCR_TIMEOUT_S,
            )
        except subprocess.TimeoutExpired as exc:
            raise OcrError("ocr_timeout") from exc
        except Exception as exc:
            raise OcrError("pdf_render_failed") from exc
        if proc.returncode != 0:
            raise OcrError("pdf_render_failed")
        pages = sorted(Path(tmp).glob("page-*.png"), key=_page_number)
        if not pages:
            raise OcrError("pdf_render_failed")
        parts = []
        remaining = MAX_OCR_CHARS
        for page in pages:
            text = _run_tesseract(binary, page)
            if text:
                parts.append(text[:remaining])
                remaining -= min(remaining, len(text))
            if remaining <= 0:
                break
    return "\n\n".join(parts)[:MAX_OCR_CHARS]


def ocr_answer(sections: list[tuple[str, str]], failed: list[str],
               unavailable: bool = False) -> str:
    """Markdown answer with the exact text read from each attachment."""
    if not sections:
        if unavailable:
            return (
                "No puedo leer texto de imágenes ahora: el motor de OCR no está "
                "disponible en el servidor."
            )
        if failed:
            return (
                "No pude leer texto en: " + ", ".join(failed) + ". Probá con una "
                "foto más nítida, derecha y con buena luz."
            )
        return "No encontré texto para extraer en los adjuntos."
    parts = ["**" + name + "**\n\n" + text for name, text in sections]
    if failed:
        parts.append("No pude leer texto en: " + ", ".join(failed) + ".")
    return "\n\n".join(parts)
