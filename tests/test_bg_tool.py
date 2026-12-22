"""Local background removal: intent, model preprocessing and HTTP flow."""
import base64
import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

import iachat.app as app_module
import iachat.bg_tool as bg
from iachat.bg_tool import BgError, is_bg_request, remove_background
from iachat.image_tool import ImageStore
from iachat.store import ConversationStore

client = TestClient(app_module.app, base_url="https://testserver")


def _png(width=400, height=300, color=(200, 80, 40)):
    out = io.BytesIO()
    Image.new("RGB", (width, height), color).save(out, format="PNG")
    return out.getvalue()


def _rgba_png():
    out = io.BytesIO()
    Image.new("RGBA", (40, 30), (10, 20, 30, 0)).save(out, format="PNG")
    return out.getvalue()


class _FakeInput:
    name = "input.1"


class FakeSession:
    def __init__(self):
        self.shapes = []

    def get_inputs(self):
        return [_FakeInput()]

    def run(self, outputs, feed):
        import numpy as np
        self.shapes.append(feed["input.1"].shape)
        mask = np.zeros((1, 1, bg.INPUT_SIZE, bg.INPUT_SIZE), dtype=np.float32)
        mask[:, :, :, bg.INPUT_SIZE // 2:] = 1.0
        return [mask]


class CaptureBackend:
    def __init__(self):
        self.images = None

    def answer(self, messages, images=None):
        self.images = images
        return "Respuesta del modelo."


def test_background_requests_are_recognized():
    for text in (
        "quitalé el fondo a esta foto", "sacale el fondo", "fondo transparente por favor",
        "quiero un PNG sin fondo", "remove the background", "background remover",
        "hacé la foto transparent png", "¿me quitás el fondo?",
    ):
        assert is_bg_request(text), text
    for text in (
        "describí el fondo de la imagen", "¿cómo quito el fondo de una foto?",
        "cambiá el fondo a azul", "", "resumí esta imagen",
    ):
        assert not is_bg_request(text), text


def test_remove_background_returns_transparent_png(monkeypatch):
    fake = FakeSession()
    monkeypatch.setattr(bg, "_session", lambda: fake)
    data = remove_background(_png(400, 300))
    assert data.startswith(b"\x89PNG\r\n\x1a\n")
    with Image.open(io.BytesIO(data)) as result:
        assert result.mode == "RGBA"
        assert result.size == (400, 300)
        alpha = result.getchannel("A")
        assert alpha.getpixel((10, 150)) == 0
        assert alpha.getpixel((390, 150)) == 255
    assert fake.shapes == [(1, 3, 320, 320)]


def test_remove_background_reports_bad_input_and_missing_engine(monkeypatch):
    with pytest.raises(BgError) as exc:
        remove_background(b"no-es-imagen")
    assert str(exc.value) == "image_unreadable"
    monkeypatch.setattr(
        bg, "_mask",
        lambda image: (_ for _ in ()).throw(BgError("bg_engine_unavailable")),
    )
    with pytest.raises(BgError) as exc:
        remove_background(_png())
    assert str(exc.value) == "bg_engine_unavailable"


def test_ensure_model_downloads_once(monkeypatch, tmp_path):
    monkeypatch.setenv("IACHAT_BG_MODEL_DIR", str(tmp_path / "models"))
    monkeypatch.setattr(bg, "MODEL_MIN_BYTES", 10)
    downloads = []
    payload = b"x" * 32

    class FakeResponse(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def fake_urlopen(request, timeout=0):
        downloads.append(request.full_url)
        return FakeResponse(payload)

    monkeypatch.setattr(bg.urllib.request, "urlopen", fake_urlopen)
    path = bg.ensure_model()
    assert path == tmp_path / "models" / bg.MODEL_FILENAME
    assert path.read_bytes() == payload
    assert bg.ensure_model() == path
    assert len(downloads) == 1
    assert "u2netp.onnx" in downloads[0]


def test_bg_answer_is_honest_when_engine_is_missing():
    from iachat.bg_tool import bg_answer
    assert "motor de recorte" in bg_answer([], [], unavailable=True)
    assert "No pude quitar el fondo de: foto.png" in bg_answer([], ["foto.png"])
    assert bg_answer([], []).startswith("No recibí")
    shown = bg_answer([("foto.png", "0" * 36)], [], skipped=["otra.png"])
    assert "/api/images/" + "0" * 36 in shown
    assert "Descargar PNG transparente" in shown and "otra.png" in shown


def test_chat_background_removal_returns_transparent_png(monkeypatch, tmp_path):
    db = str(tmp_path / "bg.db")
    monkeypatch.setattr(app_module, "store", ConversationStore(db))
    monkeypatch.setattr(app_module, "image_store", ImageStore(db))
    monkeypatch.setattr(app_module, "_signed_user", lambda cookie: "admin")
    monkeypatch.setattr(
        app_module, "get_backend",
        lambda: (_ for _ in ()).throw(AssertionError("model must not be called")),
    )
    monkeypatch.setattr("iachat.bg_tool.remove_background", lambda raw: _rgba_png())
    response = client.post("/api/chat", json={
        "text": "quitalé el fondo a esta foto",
        "attachments": [{"name": "perro.png", "content_base64": base64.b64encode(_png()).decode()}],
    })
    assert response.status_code == 200, response.text
    body = response.json()
    assert "/api/images/" in body["answer"]
    assert "Descargar PNG transparente" in body["answer"]
    image_id = body["answer"].split("/api/images/")[1][:36]
    image = client.get("/api/images/" + image_id)
    assert image.status_code == 200
    assert image.headers["content-type"] == "image/png"
    assert image.content.startswith(b"\x89PNG")


def test_chat_background_failure_is_reported_honestly(monkeypatch, tmp_path):
    db = str(tmp_path / "bg2.db")
    monkeypatch.setattr(app_module, "store", ConversationStore(db))
    monkeypatch.setattr(app_module, "image_store", ImageStore(db))
    monkeypatch.setattr(app_module, "_signed_user", lambda cookie: "admin")
    monkeypatch.setattr(
        "iachat.bg_tool.remove_background",
        lambda raw: (_ for _ in ()).throw(BgError("bg_engine_unavailable")),
    )
    response = client.post("/api/chat", json={
        "text": "sacale el fondo",
        "attachments": [{"name": "perro.png", "content_base64": base64.b64encode(_png()).decode()}],
    })
    assert response.status_code == 200, response.text
    assert "El motor de recorte no está disponible" in response.json()["answer"]


def test_photo_without_bg_intent_still_uses_the_vision_model(monkeypatch, tmp_path):
    db = str(tmp_path / "bg3.db")
    monkeypatch.setattr(app_module, "store", ConversationStore(db))
    monkeypatch.setattr(app_module, "_signed_user", lambda cookie: "admin")
    backend = CaptureBackend()
    monkeypatch.setattr(app_module, "get_backend", lambda: backend)
    response = client.post("/api/chat", json={
        "text": "¿qué muestra esta imagen?",
        "attachments": [{"name": "foto.png", "content_base64": base64.b64encode(_png()).decode()}],
    })
    assert response.status_code == 200, response.text
    assert backend.images and response.json()["answer"] == "Respuesta del modelo."
