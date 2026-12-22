"""Local OCR detection, engine calls and HTTP flow for photos and scanned PDFs."""
import base64
import io
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from iachat.attachments import extract
from iachat.ocr_tool import (
    OcrError, is_ocr_request, ocr_answer, ocr_image, ocr_pdf,
)
from iachat.store import ConversationStore
import iachat.app as app_module

client = TestClient(app_module.app, base_url="https://testserver")


def _png(text="factura total 500"):
    from PIL import Image, ImageDraw
    image = Image.new("RGB", (420, 120), "white")
    ImageDraw.Draw(image).text((10, 40), text, fill="black")
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def _blank_pdf():
    from reportlab.pdfgen import canvas
    out = io.BytesIO()
    canvas.Canvas(out).save()
    return out.getvalue()


def _file(name, raw):
    return SimpleNamespace(name=name, content_base64=base64.b64encode(raw).decode())


class CaptureBackend:
    def __init__(self):
        self.messages = None
        self.images = None

    def answer(self, messages, images=None):
        self.messages = messages
        self.images = images
        return "Respuesta del modelo."


def test_ocr_requests_are_recognized_and_summaries_are_not():
    for text in (
        "pasá a texto esta foto",
        "pasame la imagen a texto",
        "transcribí esta imagen",
        "extraé el texto de la foto",
        "leé el texto de este documento",
        "aplicá OCR a esta captura",
        "¿qué dice este cartel?",
        "extract the text from this image",
        "read the text in this photo",
    ):
        assert is_ocr_request(text), text
    for text in (
        "resumí el texto de esta imagen",
        "describí la foto",
        "¿qué muestra la imagen?",
        "hola, ¿cómo estás?",
        "",
    ):
        assert not is_ocr_request(text), text


def test_ocr_image_uses_tesseract_with_normalized_png(monkeypatch, tmp_path):
    seen = {}

    def fake_run(command, **kwargs):
        seen["command"] = command
        seen["path"] = command[1]
        seen["exists"] = __import__("os").path.exists(command[1])
        return SimpleNamespace(returncode=0, stdout="  Factura  \n\n\nTotal 500  \n", stderr="")

    monkeypatch.setattr("iachat.ocr_tool.shutil.which", lambda name: "/usr/bin/" + name)
    monkeypatch.setattr("iachat.ocr_tool.subprocess.run", fake_run)
    assert ocr_image(_png()) == "Factura\n\nTotal 500"
    assert seen["command"][2] == "stdout"
    assert seen["exists"] is True
    assert "-l" in seen["command"]


def test_ocr_image_reports_missing_engine_and_bad_bytes(monkeypatch):
    monkeypatch.setattr("iachat.ocr_tool.shutil.which", lambda name: None)
    monkeypatch.setattr("iachat.ocr_tool._tesseract_languages", lambda: "eng")
    with pytest.raises(OcrError) as exc:
        ocr_image(_png())
    assert str(exc.value) == "ocr_engine_unavailable"
    monkeypatch.setattr("iachat.ocr_tool.shutil.which", lambda name: "/usr/bin/" + name)
    with pytest.raises(OcrError) as exc:
        ocr_image(b"no-es-imagen")
    assert str(exc.value) == "image_unreadable"


def test_ocr_pdf_renders_pages_in_order_and_reads_each(monkeypatch, tmp_path):
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        if command[0].endswith("pdftoppm"):
            prefix = command[-1]
            for page in (2, 10, 1):
                open("%s-%d.png" % (prefix, page), "wb").write(b"img")
            return SimpleNamespace(returncode=0, stdout=b"", stderr=b"")
        page_number = command[1].rsplit("-", 1)[-1].split(".")[0]
        return SimpleNamespace(returncode=0, stdout="pagina " + page_number, stderr="")

    monkeypatch.setattr("iachat.ocr_tool.shutil.which", lambda name: "/usr/bin/" + name)
    monkeypatch.setattr("iachat.ocr_tool._tesseract_languages", lambda: "spa+eng")
    monkeypatch.setattr("iachat.ocr_tool.subprocess.run", fake_run)
    text = ocr_pdf(b"%PDF-fake")
    assert text == "pagina 1\n\npagina 2\n\npagina 10"
    assert calls[0][0].endswith("pdftoppm")
    assert calls[0][calls[0].index("-l") + 1] == "8"


def test_scanned_pdf_without_text_layer_uses_ocr_fallback(monkeypatch):
    monkeypatch.setattr("iachat.ocr_tool.ocr_pdf", lambda raw, max_pages=8: "Texto escaneado 123")
    text, names = extract([_file("escaneado.pdf", _blank_pdf())])
    assert names == ["escaneado.pdf"]
    assert "Texto escaneado 123" in text


def test_ocr_answer_is_honest_when_engine_is_missing():
    assert "motor de OCR" in ocr_answer([], [], unavailable=True)
    assert "No pude leer texto en: foto.png" in ocr_answer([], ["foto.png"])
    assert ocr_answer([("foto.png", "Hola")], []) == "**foto.png**\n\nHola"


def test_ocr_request_on_photo_returns_text_without_model(monkeypatch, tmp_path):
    monkeypatch.setattr(app_module, "store", ConversationStore(str(tmp_path / "ocr.db")))
    monkeypatch.setattr(app_module, "_signed_user", lambda cookie: "admin")
    monkeypatch.setattr(
        app_module, "get_backend",
        lambda: (_ for _ in ()).throw(AssertionError("model must not be called")),
    )
    monkeypatch.setattr("iachat.ocr_tool.ocr_image", lambda raw: "Factura B 0001\nTotal 500")
    payload = base64.b64encode(_png()).decode()
    response = client.post("/api/chat", json={
        "text": "pasá a texto esta foto",
        "attachments": [{"name": "factura.png", "content_base64": payload}],
    })
    assert response.status_code == 200, response.text
    body = response.json()
    assert "Factura B 0001" in body["answer"] and "Total 500" in body["answer"]
    assert "factura.png" in body["history"][-2]["content"]
    assert payload not in repr(body["history"])


def test_ocr_request_on_unreadable_photo_is_honest(monkeypatch, tmp_path):
    monkeypatch.setattr(app_module, "store", ConversationStore(str(tmp_path / "ocr2.db")))
    monkeypatch.setattr(app_module, "_signed_user", lambda cookie: "admin")
    monkeypatch.setattr("iachat.ocr_tool.ocr_image", lambda raw: "")
    response = client.post("/api/chat", json={
        "text": "transcribí esta foto",
        "attachments": [{"name": "borrosa.png", "content_base64": base64.b64encode(_png()).decode()}],
    })
    assert response.status_code == 200, response.text
    assert "No pude leer texto en: borrosa.png" in response.json()["answer"]


def test_photo_without_ocr_intent_still_uses_the_vision_model(monkeypatch, tmp_path):
    monkeypatch.setattr(app_module, "store", ConversationStore(str(tmp_path / "ocr3.db")))
    monkeypatch.setattr(app_module, "_signed_user", lambda cookie: "admin")
    backend = CaptureBackend()
    monkeypatch.setattr(app_module, "get_backend", lambda: backend)
    response = client.post("/api/chat", json={
        "text": "¿qué muestra esta imagen?",
        "attachments": [{"name": "foto.png", "content_base64": base64.b64encode(_png()).decode()}],
    })
    assert response.status_code == 200, response.text
    assert backend.images and response.json()["answer"] == "Respuesta del modelo."
