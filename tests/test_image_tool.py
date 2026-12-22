"""Image generation requests, provider fallback, storage and HTTP delivery."""
from fastapi.testclient import TestClient

from iachat.image_tool import (
    ImageGenerationError, ImageStore, generate_image, generated_image_answer,
    image_request_prompt, is_image_request,
)
from iachat.tools import is_tool_request
from iachat.web_planner import plan_web_lookup

import iachat.app as app_module
from iachat.app import app

client = TestClient(app, base_url="https://testserver")

JPEG = b"\xff\xd8\xff\xe0" + b"jpeg-data" * 10


class _Response:
    def __init__(self, status_code=200, content=JPEG, content_type="image/jpeg",
                 payload=None):
        self.status_code = status_code
        self.content = content
        self.headers = {"content-type": content_type}
        self._payload = payload

    def json(self):
        return self._payload


def test_creation_requests_are_recognized():
    for text in (
        "generá una imagen de un gato astronauta",
        "hacé una foto realista de un zorro rojo",
        "mostrame una imagen de un paisaje nevado",
        "dibujá un castillo al atardecer",
        "dibujame un perro con sombrero",
        "quiero una ilustración de una ciudad futurista",
        "me podés generar una imagen de un faro en la tormenta",
        "una imagen de un gato con sombrero",
        "create an image of a red apple on a table",
        "draw a cat wearing sunglasses",
    ):
        assert is_image_request(text), text


def test_analysis_and_search_requests_are_not_image_creation():
    for text in (
        "analizá esta imagen",
        "describí la foto que te mandé",
        "buscá imágenes de gatos",
        "encontrá una foto de un castillo",
        "¿qué es una imagen vectorial?",
        "¿qué muestra la imagen?",
        "hacé un resumen de una imagen",
        "dame información de una foto",
        "quiero saber cómo se genera una imagen",
        "hola, ¿cómo estás?",
    ):
        assert not is_image_request(text), text
        assert image_request_prompt(text) is None, text


def test_prompt_extraction_strips_the_request_wrapper():
    assert image_request_prompt("generá una imagen de un gato astronauta") == "un gato astronauta"
    assert image_request_prompt("hacé una foto realista de un zorro rojo") == "un zorro rojo"
    assert image_request_prompt("mostrame una imagen que muestre un faro al atardecer") == "un faro al atardecer"
    assert image_request_prompt("dibujá un castillo al atardecer") == "un castillo al atardecer"
    assert image_request_prompt("dibujá una imagen de un perro") == "un perro"
    assert image_request_prompt("create an image of a red apple") == "a red apple"
    assert image_request_prompt("draw a cat with sunglasses") == "a cat with sunglasses"
    # No visual content means no generation; the normal chat flow handles it.
    assert image_request_prompt("generá una imagen") is None
    assert image_request_prompt("mostrame una foto") is None


def test_image_requests_skip_web_search():
    assert is_tool_request("generá una imagen de un gato")
    plan = plan_web_lookup("generá una imagen de un gato")
    assert plan.action == "answer" and plan.reason == "local_tool"


def test_pollinations_is_used_without_credentials_and_validated(monkeypatch):
    monkeypatch.delenv("CLOUDFLARE_API_TOKEN", raising=False)
    monkeypatch.delenv("WORKERS_AI_API", raising=False)
    monkeypatch.delenv("CLOUDFLARE_ACCOUNT_ID", raising=False)
    monkeypatch.delenv("CLOUDFLARE_WORKERS_AI_BASE_URL", raising=False)
    seen = {}

    def fake_get(url, **kwargs):
        seen["url"] = url
        seen["params"] = kwargs["params"]
        return _Response()

    monkeypatch.setattr("iachat.image_tool.httpx.get", fake_get)
    data, mime, provider = generate_image("un gato astronauta")
    assert (data, mime, provider) == (JPEG, "image/jpeg", "pollinations")
    assert seen["url"].startswith("https://image.pollinations.ai/prompt/")
    assert seen["params"]["width"] == 768 and seen["params"]["height"] == 768

    # An HTML error page with status 200 must never be saved as an image.
    monkeypatch.setattr(
        "iachat.image_tool.httpx.get",
        lambda url, **kwargs: _Response(content=b"<html>error</html>", content_type="text/html"),
    )
    try:
        generate_image("un gato")
        assert False, "expected failure"
    except ImageGenerationError:
        pass


def test_cloudflare_is_tried_first_when_configured(monkeypatch):
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "test-token")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "account123")
    calls = []

    def fake_post(url, headers, json, timeout):
        calls.append((url, headers, json))
        return _Response()

    monkeypatch.setattr("iachat.image_tool.httpx.post", fake_post)
    monkeypatch.setattr(
        "iachat.image_tool.httpx.get",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("pollinations not expected")),
    )
    data, mime, provider = generate_image("un faro")
    assert (mime, provider) == ("image/jpeg", "cloudflare")
    assert calls[0][0] == (
        "https://api.cloudflare.com/client/v4/accounts/account123/ai/run/"
        "@cf/black-forest-labs/flux-1-schnell"
    )
    assert calls[0][1] == {"Authorization": "Bearer test-token"}
    assert calls[0][2] == {"prompt": "un faro"}


def test_workers_ai_api_alias_is_used_as_token(monkeypatch):
    monkeypatch.delenv("CLOUDFLARE_API_TOKEN", raising=False)
    monkeypatch.setenv("WORKERS_AI_API", "alias-token")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "account123")
    seen = []

    def fake_post(url, headers, json, timeout):
        seen.append(headers)
        return _Response()

    monkeypatch.setattr("iachat.image_tool.httpx.post", fake_post)
    data, mime, provider = generate_image("un faro")
    assert provider == "cloudflare"
    assert seen[0] == {"Authorization": "Bearer alias-token"}


def test_cloudflare_failure_falls_back_to_pollinations(monkeypatch):
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "test-token")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "account123")
    monkeypatch.setattr(
        "iachat.image_tool.httpx.post",
        lambda *a, **k: _Response(status_code=500),
    )
    monkeypatch.setattr("iachat.image_tool.httpx.get", lambda *a, **k: _Response())
    data, mime, provider = generate_image("un faro")
    assert provider == "pollinations"


def test_cloudflare_base_url_supplies_account_id(monkeypatch):
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "test-token")
    monkeypatch.delenv("CLOUDFLARE_ACCOUNT_ID", raising=False)
    monkeypatch.setenv(
        "CLOUDFLARE_WORKERS_AI_BASE_URL",
        "https://api.cloudflare.com/client/v4/accounts/abc999/ai",
    )
    seen = []

    def fake_post(url, **kwargs):
        seen.append(url)
        return _Response()

    monkeypatch.setattr("iachat.image_tool.httpx.post", fake_post)
    data, mime, provider = generate_image("un faro")
    assert provider == "cloudflare"
    assert "accounts/abc999/ai/run/" in seen[0]


def test_store_is_owner_scoped_and_http_serves_the_image(monkeypatch):
    monkeypatch.setattr(app_module, "image_store", ImageStore(":memory:"))
    monkeypatch.setattr(app_module, "_signed_user", lambda cookie: "admin")
    monkeypatch.setattr(
        app_module, "get_backend",
        lambda: (_ for _ in ()).throw(AssertionError("model must not be called")),
    )
    monkeypatch.setattr(
        "iachat.image_tool.generate_image",
        lambda prompt: (JPEG, "image/jpeg", "pollinations"),
    )
    response = client.post("/api/chat", json={"text": "generá una imagen de un gato astronauta"})
    assert response.status_code == 200
    answer = response.json()["answer"]
    assert "![ " in answer and "un gato astronauta" in answer
    image_id = answer.split("/api/images/")[1].split(")")[0].split("?")[0]
    assert len(image_id) == 36
    inline = client.get("/api/images/" + image_id)
    assert inline.status_code == 200
    assert inline.headers["content-type"] == "image/jpeg"
    assert inline.headers["content-disposition"].startswith("inline;")
    assert inline.content == JPEG
    download = client.get("/api/images/" + image_id + "?download=1")
    assert download.headers["content-disposition"].startswith("attachment;")
    # Another owner cannot read the image.
    assert app_module.image_store.get("otro", image_id) is None
    assert client.get("/api/images/" + "0" * 36).status_code == 404
    # History keeps the image reference so a reload renders it again.
    history = response.json()["history"]
    assert "/api/images/" + image_id in history[-1]["content"]


def test_provider_failure_is_reported_without_a_fake_image(monkeypatch):
    monkeypatch.setattr(app_module, "image_store", ImageStore(":memory:"))
    monkeypatch.setattr(app_module, "_signed_user", lambda cookie: "admin")
    monkeypatch.setattr(
        "iachat.image_tool.generate_image",
        lambda prompt: (_ for _ in ()).throw(ImageGenerationError("image_provider_unavailable")),
    )
    response = client.post("/api/chat", json={"text": "dibujá un castillo al atardecer"})
    assert response.status_code == 200
    answer = response.json()["answer"]
    assert "No pude generar la imagen" in answer
    assert "/api/images/" not in answer


def test_generated_answer_contains_inline_image_and_download_link():
    answer = generated_image_answer("a" * 36, "un gato")
    assert "![ un gato ](/api/images/" + "a" * 36 + ")" in answer
    assert "[Descargar imagen](/api/images/" + "a" * 36 + "?download=1)" in answer


def test_math_generation_helper_does_not_confuse_plain_questions():
    # A plain question about images must still reach the normal answer flow.
    assert not is_image_request("¿cómo puedo generar imágenes con IA?")


def test_chat_ui_renders_only_owner_image_endpoint():
    from iachat.web import HTML
    assert "element.className='gen-image'" in HTML
    assert "element.src=imgParts[2]" in HTML
    assert "\\/api\\/images\\/[a-f0-9-]{36}" in HTML
