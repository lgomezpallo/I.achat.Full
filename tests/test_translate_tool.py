"""Translation parsing, chunking and HTTP flow."""
import base64

import pytest
from fastapi.testclient import TestClient

import iachat.app as app_module
from iachat.file_workspace import FileWorkspace, validate_name
from iachat.store import ConversationStore
from iachat.tools import is_tool_request
from iachat.translate_tool import (
    TranslationError, source_from_history, sources_from_documents,
    split_for_translation, translate_text, translation_filename,
    translation_request,
)

client = TestClient(app_module.app, base_url="https://testserver")


class CaptureBackend:
    def __init__(self, answer="Hello world"):
        self.calls = []
        self._answer = answer

    def answer(self, messages, images=None):
        self.calls.append(messages)
        return self._answer


def test_translation_orders_parse_target_and_inline_text():
    req = translation_request("traducí al inglés: hola mundo")
    assert req.target == "inglés" and req.source == "hola mundo"
    req = translation_request('traducí "buen día" al inglés')
    assert req.target == "inglés" and req.source == "buen día"
    req = translation_request("translate this to French: hello")
    assert req.target == "francés" and req.source == "hello"
    req = translation_request("traducí al inglés hola mundo")
    assert req.source == "hola mundo"
    req = translation_request("pasá este texto al portugués")
    assert req.target == "portugués" and req.source is None and req.from_context


def test_non_orders_and_missing_target_are_ignored():
    for text in (
        "traducí este texto",
        "¿cómo se traduce hola al inglés?",
        "la traducción al inglés es difícil",
        "Traducí cómo se dice buen día en italiano",
        "hola mundo",
        "",
    ):
        assert translation_request(text) is None, text


def test_translation_orders_do_not_trigger_local_tools():
    # The web planner already treats translation as self-contained.
    assert not is_tool_request("traducí al inglés: hola mundo")
    assert not is_tool_request("translate this to English: hello")
    assert is_tool_request("leé la última respuesta en voz alta")


def test_split_for_translation_respects_limit_and_paragraphs():
    text = ("Párrafo uno. " * 300).strip()
    chunks = split_for_translation(text, limit=1000)
    assert all(len(chunk) <= 1000 for chunk in chunks)
    assert " ".join(chunks).split() == text.split()


def test_translate_text_uses_strict_prompt_and_joins_chunks():
    backend = CaptureBackend("Hello world")
    text = ("Frase larga para probar el corte. " * 300).strip()
    translated = translate_text(backend, text, "inglés")
    assert len(backend.calls) >= 2
    first = backend.calls[0]
    assert len(first) == 1 and first[0]["role"] == "user"
    assert "inglés" in first[0]["content"] and "solamente la traducción" in first[0]["content"]
    assert "TEXTO A TRADUCIR:" in first[0]["content"]
    assert translated == "\n\n".join(["Hello world"] * len(backend.calls))


def test_translate_text_reports_provider_failures():
    class Broken:
        def answer(self, messages, images=None):
            raise RuntimeError("router_down")

    with pytest.raises(TranslationError):
        translate_text(Broken(), "hola", "inglés")


def test_translation_filename_is_safe_and_valid():
    name = translation_filename("factura marzo.pdf", "inglés")
    assert validate_name(name)
    assert name.endswith(".txt") and name.startswith("traduccion-") and len(name) <= 80
    long_name = translation_filename("x" * 180 + ".pdf", "español")
    assert validate_name(long_name) and len(long_name) <= 80


def test_source_from_history_prefers_user_text_or_assistant_on_request():
    history = [
        {"role": "user", "content": "Texto original en español"},
        {"role": "assistant", "content": "Respuesta del asistente"},
    ]
    assert source_from_history(history, "traducilo al inglés") == "Texto original en español"
    assert source_from_history(history, "traducí tu respuesta al inglés") == "Respuesta del asistente"
    assert source_from_history([], "traducilo al inglés") is None


def test_sources_from_documents_reads_documents_and_audio_blocks():
    context = (
        "[DOCUMENTO: carta.txt]\nHola mundo\n[/DOCUMENTO]\n\n"
        "[AUDIO: nota.ogg]\nBuenos días\n[/AUDIO]"
    )
    assert sources_from_documents(context) == [
        ("carta.txt", "Hola mundo"), ("nota.ogg", "Buenos días"),
    ]


def test_chat_translates_inline_text_without_model_chat(monkeypatch, tmp_path):
    db = str(tmp_path / "tr.db")
    monkeypatch.setattr(app_module, "store", ConversationStore(db))
    monkeypatch.setattr(app_module, "file_workspace", FileWorkspace(db))
    monkeypatch.setattr(app_module, "_signed_user", lambda cookie: "admin")
    backend = CaptureBackend("Hello world")
    monkeypatch.setattr(app_module, "get_backend", lambda: backend)
    response = client.post("/api/chat", json={"text": "traducí al inglés: hola mundo"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["answer"] == "Hello world"
    sent = backend.calls[0][-1]["content"]
    assert sent.endswith("TEXTO A TRADUCIR:\nhola mundo")
    assert "inglés" in sent and "solamente la traducción" in sent


def test_chat_translates_attached_document_and_offers_download(monkeypatch, tmp_path):
    db = str(tmp_path / "tr2.db")
    monkeypatch.setattr(app_module, "store", ConversationStore(db))
    workspace = FileWorkspace(db)
    monkeypatch.setattr(app_module, "file_workspace", workspace)
    monkeypatch.setattr(app_module, "_signed_user", lambda cookie: "admin")
    monkeypatch.setattr(
        app_module, "get_backend",
        lambda: CaptureBackend("Hello world from the document"),
    )
    raw = "Hola mundo desde el documento".encode()
    response = client.post("/api/chat", json={
        "text": "traducí este documento al inglés",
        "attachments": [{"name": "carta.txt", "content_base64": base64.b64encode(raw).decode()}],
    })
    assert response.status_code == 200, response.text
    body = response.json()
    assert "Hello world from the document" in body["answer"]
    assert "/api/files/" in body["answer"] and "Descargar traducción" in body["answer"]
    files = workspace.list("admin")
    assert files and files[0]["name"] == "traduccion-carta-al-ingles.txt"
    download = client.get("/api/files/" + files[0]["id"] + "/download")
    assert download.status_code == 200
    assert "Hello world from the document" in download.text


def test_chat_reports_translation_failure_honestly(monkeypatch, tmp_path):
    db = str(tmp_path / "tr3.db")
    monkeypatch.setattr(app_module, "store", ConversationStore(db))
    monkeypatch.setattr(app_module, "_signed_user", lambda cookie: "admin")

    class Broken:
        def answer(self, messages, images=None):
            raise RuntimeError("router_down")

    monkeypatch.setattr(app_module, "get_backend", lambda: Broken())
    response = client.post("/api/chat", json={"text": "traducí al inglés: hola"})
    assert response.status_code == 200, response.text
    assert "No pude traducir ahora" in response.json()["answer"]


def test_chat_translates_previous_message_when_no_text_given(monkeypatch, tmp_path):
    db = str(tmp_path / "tr4.db")
    monkeypatch.setattr(app_module, "store", ConversationStore(db))
    monkeypatch.setattr(app_module, "file_workspace", FileWorkspace(db))
    monkeypatch.setattr(app_module, "_signed_user", lambda cookie: "admin")
    backend = CaptureBackend("Good morning")
    monkeypatch.setattr(app_module, "get_backend", lambda: backend)
    conversation = "22222222-2222-2222-2222-222222222222"
    app_module.store.put(conversation, [
        {"role": "user", "content": "Buenos días"},
        {"role": "assistant", "content": "Hola"},
    ], "admin", "")
    response = client.post("/api/chat", json={
        "conversation_id": conversation, "text": "traducilo al inglés",
    })
    assert response.status_code == 200, response.text
    assert "Good morning" in response.json()["answer"]
    assert backend.calls[-1][-1]["content"].endswith("TEXTO A TRADUCIR:\nBuenos días")
