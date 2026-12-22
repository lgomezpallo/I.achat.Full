"""Audio attachment validation, Groq Whisper transcription and HTTP flow."""
import base64
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from iachat.audio_tool import (
    AudioError, AudioTranscriptionError, audio_transcript_answer, extract_audio,
    transcribe_audio,
)
from iachat.store import ConversationStore
import iachat.app as app_module

client = TestClient(app_module.app, base_url="https://testserver")

OGG = b"OggS" + b"\x00" * 32 + b"voice-note"
WEBM = b"\x1a\x45\xdf\xa3" + b"\x00" * 32 + b"voice-note"
WAV = b"RIFF" + b"\x00\x00\x00\x00" + b"WAVE" + b"\x00" * 16


def _file(name, raw):
    return SimpleNamespace(name=name, content_base64=base64.b64encode(raw).decode())


class _Response:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload
        self.text = text

    def json(self):
        return self._payload


class CaptureBackend:
    def __init__(self):
        self.messages = None
        self.images = None

    def answer(self, messages, images=None):
        self.messages = messages
        self.images = images
        return "Respuesta sobre el audio."


def test_audio_validation_accepts_real_containers_and_rejects_fakes():
    items, names = extract_audio([
        _file("nota.ogg", OGG), _file("grabacion.webm", WEBM), _file("voz.wav", WAV),
    ])
    assert names == ["nota.ogg", "grabacion.webm", "voz.wav"]
    assert items[0][2] == "audio/ogg" and items[1][2] == "audio/webm"
    with pytest.raises(AudioError):
        extract_audio([_file("falsa.ogg", b"no-es-audio")])
    with pytest.raises(AudioError):
        extract_audio([_file("nota.txt", b"hola")])
    with pytest.raises(AudioError):
        extract_audio([_file("grande.wav", b"RIFF\x00\x00\x00\x00WAVE" + b"\x00" * 8_000_001)])
    with pytest.raises(AudioError):
        extract_audio([_file(f"n{i}.ogg", OGG) for i in range(4)])


def test_transcribe_calls_groq_with_key_and_reads_text(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    seen = {}

    def fake_post(url, headers, files, data, timeout):
        seen.update(url=url, headers=headers, data=data, filename=files["file"][0])
        return _Response(200, {"text": "  Hola, esto es una prueba.  "})

    monkeypatch.setattr("iachat.audio_tool.httpx.post", fake_post)
    assert transcribe_audio(OGG, "nota.ogg", "audio/ogg") == "Hola, esto es una prueba."
    assert seen["url"] == "https://api.groq.com/openai/v1/audio/transcriptions"
    assert seen["headers"] == {"Authorization": "Bearer test-key"}
    assert seen["data"]["model"] == "whisper-large-v3-turbo"
    assert seen["filename"] == "nota.ogg"


def test_missing_key_and_provider_errors_are_honest(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_TRANSCRIPTION_API_KEY", raising=False)
    with pytest.raises(AudioTranscriptionError):
        transcribe_audio(OGG, "nota.ogg", "audio/ogg")
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.setattr(
        "iachat.audio_tool.httpx.post",
        lambda *a, **k: _Response(429, {}, "rate limited"),
    )
    with pytest.raises(AudioTranscriptionError):
        transcribe_audio(OGG, "nota.ogg", "audio/ogg")
    monkeypatch.setattr(
        "iachat.audio_tool.httpx.post",
        lambda *a, **k: _Response(200, {"text": "  "}),
    )
    with pytest.raises(AudioTranscriptionError):
        transcribe_audio(OGG, "nota.ogg", "audio/ogg")


def test_retired_model_falls_back_to_whisper_large_v3(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    models = []

    def fake_post(url, headers, files, data, timeout):
        models.append(data["model"])
        if len(models) == 1:
            return _Response(404, {"error": "model not found"}, "model_not_found")
        return _Response(200, {"text": "ok"})

    monkeypatch.setattr("iachat.audio_tool.httpx.post", fake_post)
    assert transcribe_audio(OGG, "nota.ogg", "audio/ogg") == "ok"
    assert models == ["whisper-large-v3-turbo", "whisper-large-v3"]


def test_audio_only_message_returns_transcript_without_model(monkeypatch, tmp_path):
    monkeypatch.setattr(app_module, "store", ConversationStore(str(tmp_path / "audio.db")))
    monkeypatch.setattr(app_module, "_signed_user", lambda cookie: "admin")
    monkeypatch.setattr(
        app_module, "get_backend",
        lambda: (_ for _ in ()).throw(AssertionError("model must not be called")),
    )
    monkeypatch.setattr(
        "iachat.audio_tool.transcribe_audio",
        lambda raw, filename, mime: "Comprar pan y llamar al plomero.",
    )
    payload = base64.b64encode(OGG).decode()
    response = client.post("/api/chat", json={
        "text": "", "attachments": [{"name": "nota.ogg", "content_base64": payload}],
    })
    assert response.status_code == 200, response.text
    body = response.json()
    assert "Comprar pan y llamar al plomero." in body["answer"]
    assert "nota.ogg" in body["history"][-2]["content"]
    assert payload not in repr(body["history"])


def test_audio_with_text_passes_transcript_to_backend(monkeypatch, tmp_path):
    monkeypatch.setattr(app_module, "store", ConversationStore(str(tmp_path / "audio2.db")))
    monkeypatch.setattr(app_module, "_signed_user", lambda cookie: "admin")
    backend = CaptureBackend()
    monkeypatch.setattr(app_module, "get_backend", lambda: backend)
    monkeypatch.setattr(
        "iachat.audio_tool.transcribe_audio",
        lambda raw, filename, mime: "El presupuesto es de 500 pesos.",
    )
    response = client.post("/api/chat", json={
        "text": "Resumí esta nota",
        "attachments": [{"name": "nota.webm", "content_base64": base64.b64encode(WEBM).decode()}],
    })
    assert response.status_code == 200, response.text
    assert "El presupuesto es de 500 pesos." in backend.messages[-1]["content"]
    assert "[AUDIO: nota.webm]" in backend.messages[-1]["content"]
    assert response.json()["answer"] == "Respuesta sobre el audio."


def test_failed_transcription_is_reported_without_a_fake_transcript(monkeypatch, tmp_path):
    monkeypatch.setattr(app_module, "store", ConversationStore(str(tmp_path / "audio3.db")))
    monkeypatch.setattr(app_module, "_signed_user", lambda cookie: "admin")
    monkeypatch.setattr(
        "iachat.audio_tool.transcribe_audio",
        lambda raw, filename, mime: (_ for _ in ()).throw(
            AudioTranscriptionError("transcription_unavailable")
        ),
    )
    response = client.post("/api/chat", json={
        "text": "", "attachments": [{"name": "nota.ogg", "content_base64": base64.b64encode(OGG).decode()}],
    })
    assert response.status_code == 200, response.text
    assert "No pude transcribir el audio" in response.json()["answer"]
    assert audio_transcript_answer([], ["nota.ogg"]).startswith("No pude transcribir el audio")


def test_invalid_audio_attachment_is_rejected(monkeypatch, tmp_path):
    monkeypatch.setattr(app_module, "store", ConversationStore(str(tmp_path / "audio4.db")))
    monkeypatch.setattr(app_module, "_signed_user", lambda cookie: "admin")
    response = client.post("/api/chat", json={
        "text": "",
        "attachments": [{"name": "falso.ogg", "content_base64": base64.b64encode(b"no-audio").decode()}],
    })
    assert response.status_code == 422
    assert response.json()["detail"] == "audio_signature_invalid"


def test_chat_ui_offers_audio_picker_and_voice_recording():
    from iachat.web import HTML
    for element in ("pickAudio", "recordVoice", "audioAttachments"):
        assert f'id="{element}"' in HTML
    assert "startVoiceRecording" in HTML
    assert "audioInput.onchange=addSelectedFiles" in HTML
