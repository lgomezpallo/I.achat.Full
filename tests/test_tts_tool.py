"""Text-to-speech voices, read-aloud intent and HTTP flow."""
import pytest
from fastapi.testclient import TestClient

import iachat.app as app_module
from iachat.store import ConversationStore
from iachat.tools import is_tool_request
from iachat.tts_tool import (
    DEFAULT_VOICE, VOICES, AudioStore, TtsError, clean_speech_text,
    default_voice, is_tts_request, source_text_for_tts, synthesize,
    tts_answer, voice_from_text, voices_payload,
)

client = TestClient(app_module.app, base_url="https://testserver")
MP3 = b"\xff\xf3\x64\xc4" + b"\x00" * 120


class FakeResponse:
    def __init__(self, status_code=200, content=MP3):
        self.status_code = status_code
        self.content = content


def _env(monkeypatch):
    monkeypatch.setenv("WORKERS_AI_API", "test-token")
    monkeypatch.delenv("CLOUDFLARE_API_TOKEN", raising=False)
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "acc123")
    monkeypatch.delenv("CLOUDFLARE_WORKERS_AI_BASE_URL", raising=False)
    monkeypatch.delenv("IACHAT_TTS_VOICE", raising=False)


def test_voices_catalog_has_ten_spanish_voices_and_default():
    assert len(VOICES) == 10
    assert "celeste" in VOICES and "nestor" in VOICES
    assert default_voice() == DEFAULT_VOICE
    labels = [voice["label"] for voice in voices_payload()]
    assert any("Celeste" in label for label in labels)


def test_voice_from_text_names_and_genders():
    assert voice_from_text("leé esto con la voz de Estrella") == "estrella"
    assert voice_from_text("con la voz de Álvaro") == "alvaro"
    assert voice_from_text("en voz femenina") == "celeste"
    assert voice_from_text("usá voz de hombre") == "nestor"
    assert voice_from_text("leé esto") is None


def test_read_aloud_requests_are_recognized():
    for text in (
        "leé la última respuesta en voz alta", "leelo en voz alta",
        "decime hola en voz alta", "generá un audio que diga: hola",
        "pasá la respuesta a audio", "read this aloud",
        "¿Podés leer esto en voz alta?",
    ):
        assert is_tts_request(text), text
    for text in (
        "¿cómo se dice hola en voz alta?", "transcribí este audio",
        "resumí este texto", "",
    ):
        assert not is_tts_request(text), text


def test_tts_requests_skip_web_search():
    assert is_tool_request("leé la última respuesta en voz alta")
    assert not is_tool_request("Decime cuánto cuesta la renovación del DNI")


def test_clean_speech_text_strips_markdown():
    text = "**Hola** [ver](https://x.test)\n\n```\ncode\n```\n![foto](/api/images/abc)"
    cleaned = clean_speech_text(text)
    assert "Hola" in cleaned and "ver" in cleaned
    assert "code" not in cleaned and "https://" not in cleaned


def test_synthesize_calls_workers_ai_with_voice_and_chunks(monkeypatch):
    _env(monkeypatch)
    calls = []

    def fake_post(url, headers, json, timeout):
        calls.append((url, headers, json))
        return FakeResponse(200, MP3)

    monkeypatch.setattr("iachat.tts_tool.httpx.post", fake_post)
    long_text = ("Hola mundo. " * 200).strip()
    data, mime = synthesize(long_text, "nestor")
    assert mime == "audio/mpeg" and data == MP3 * len(calls)
    assert len(calls) >= 2
    assert all(call[2]["speaker"] == "nestor" for call in calls)
    assert all(len(call[2]["text"]) <= 1800 for call in calls)
    assert calls[0][0] == (
        "https://api.cloudflare.com/client/v4/accounts/acc123/ai/run/"
        "@cf/deepgram/aura-2-es"
    )
    assert calls[0][1]["Authorization"] == "Bearer test-token"


def test_synthesize_reports_missing_config_and_provider_errors(monkeypatch):
    monkeypatch.delenv("WORKERS_AI_API", raising=False)
    monkeypatch.delenv("CLOUDFLARE_API_TOKEN", raising=False)
    monkeypatch.delenv("CLOUDFLARE_ACCOUNT_ID", raising=False)
    monkeypatch.delenv("CLOUDFLARE_WORKERS_AI_BASE_URL", raising=False)
    with pytest.raises(TtsError) as exc:
        synthesize("Hola")
    assert str(exc.value) == "tts_not_configured"
    _env(monkeypatch)
    monkeypatch.setattr("iachat.tts_tool.httpx.post", lambda *a, **k: FakeResponse(429, b""))
    with pytest.raises(TtsError) as exc:
        synthesize("Hola")
    assert str(exc.value) == "tts_rate_limited"
    monkeypatch.setattr("iachat.tts_tool.httpx.post", lambda *a, **k: FakeResponse(200, b"not-mp3"))
    with pytest.raises(TtsError) as exc:
        synthesize("Hola")
    assert str(exc.value) == "tts_invalid_audio"
    with pytest.raises(TtsError) as exc:
        synthesize("Hola", "inexistente")
    assert str(exc.value) == "unknown_voice"


def test_source_text_prefers_inline_text_quotes_and_history():
    history = [{"role": "user", "content": "Pregunta"},
               {"role": "assistant", "content": "**Respuesta** anterior"}]
    assert source_text_for_tts("leé en voz alta: hola mundo", history) == "hola mundo"
    assert source_text_for_tts('decí "buen día" en voz alta', history) == "buen día"
    assert source_text_for_tts("leé en voz alta hola mundo", history) == "hola mundo"
    assert source_text_for_tts(
        "leé tu última respuesta en voz alta con voz de Néstor", history
    ) == "**Respuesta** anterior"
    assert source_text_for_tts("leé esto en voz alta", []) is None


def test_tts_answer_is_honest_without_audio():
    assert "No pude generar el audio" in tts_answer(None, "celeste")
    answer = tts_answer("0" * 36, "nestor")
    assert "Néstor" in answer and "/api/audio/" + "0" * 36 in answer


def test_tts_endpoints_require_auth(monkeypatch):
    monkeypatch.setattr(app_module, "_signed_user", lambda cookie: None)
    assert client.post("/api/tts", json={"text": "Hola"}).status_code == 401
    assert client.get("/api/audio/" + "0" * 36).status_code == 401
    assert client.get("/api/tts/voices").status_code == 401


def test_tts_endpoints_return_audio_and_voices(monkeypatch, tmp_path):
    monkeypatch.setattr(app_module, "_signed_user", lambda cookie: "admin")
    monkeypatch.setattr(app_module, "audio_store", AudioStore(str(tmp_path / "tts.db")))
    monkeypatch.setattr(
        "iachat.tts_tool.synthesize", lambda text, voice=None: (MP3, "audio/mpeg")
    )
    voices = client.get("/api/tts/voices")
    assert voices.status_code == 200
    body = voices.json()
    assert len(body["voices"]) == 10 and body["default"] in VOICES
    response = client.post("/api/tts", json={"text": "Hola", "voice": "nestor"})
    assert response.status_code == 200
    assert response.headers["content-type"] == "audio/mpeg"
    assert response.content == MP3


def test_tts_endpoint_reports_unavailable_honestly(monkeypatch, tmp_path):
    monkeypatch.setattr(app_module, "_signed_user", lambda cookie: "admin")

    def boom(text, voice=None):
        raise TtsError("tts_not_configured")

    monkeypatch.setattr("iachat.tts_tool.synthesize", boom)
    response = client.post("/api/tts", json={"text": "Hola"})
    assert response.status_code == 503
    assert response.json()["detail"] == "tts_not_configured"


def test_chat_read_aloud_command_produces_stored_audio(monkeypatch, tmp_path):
    db = str(tmp_path / "tts-chat.db")
    monkeypatch.setattr(app_module, "store", ConversationStore(db))
    monkeypatch.setattr(app_module, "audio_store", AudioStore(db))
    monkeypatch.setattr(app_module, "_signed_user", lambda cookie: "admin")
    monkeypatch.setenv("IACHAT_TTS_VOICE", "celeste")
    monkeypatch.setattr(
        app_module, "get_backend",
        lambda: (_ for _ in ()).throw(AssertionError("model must not be called")),
    )
    seen = {}

    def fake_synth(text, voice=None):
        seen["text"] = text
        seen["voice"] = voice
        return MP3, "audio/mpeg"

    monkeypatch.setattr("iachat.tts_tool.synthesize", fake_synth)
    response = client.post("/api/chat", json={"text": "leé en voz alta: hola mundo"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert seen == {"text": "hola mundo", "voice": "celeste"}
    assert "/api/audio/" in body["answer"] and "Celeste" in body["answer"]
    audio_id = body["answer"].split("/api/audio/")[1][:36]
    audio = client.get("/api/audio/" + audio_id)
    assert audio.status_code == 200 and audio.content == MP3
    download = client.get("/api/audio/" + audio_id + "?download=1")
    assert "attachment" in download.headers["content-disposition"]
    assert app_module.audio_store.get("otro", audio_id) is None


def test_chat_reads_previous_answer_with_requested_voice(monkeypatch, tmp_path):
    db = str(tmp_path / "tts-chat2.db")
    monkeypatch.setattr(app_module, "store", ConversationStore(db))
    monkeypatch.setattr(app_module, "audio_store", AudioStore(db))
    monkeypatch.setattr(app_module, "_signed_user", lambda cookie: "admin")
    monkeypatch.setattr(
        app_module, "get_backend",
        lambda: (_ for _ in ()).throw(AssertionError("model must not be called")),
    )
    conversation = "11111111-1111-1111-1111-111111111111"
    app_module.store.put(conversation, [
        {"role": "user", "content": "Hola"},
        {"role": "assistant", "content": "**Hola** mundo"},
    ], "admin", "")
    seen = {}

    def fake_synth(text, voice=None):
        seen.update(text=text, voice=voice)
        return MP3, "audio/mpeg"

    monkeypatch.setattr("iachat.tts_tool.synthesize", fake_synth)
    response = client.post("/api/chat", json={
        "conversation_id": conversation,
        "text": "leé tu última respuesta en voz alta con voz de Néstor",
    })
    assert response.status_code == 200, response.text
    assert seen == {"text": "**Hola** mundo", "voice": "nestor"}
    assert "Néstor" in response.json()["answer"]


def test_chat_ui_supports_voice_picker_and_audio_player():
    from iachat.web import HTML
    assert 'id="ttsVoice"' in HTML
    assert "/api/tts" in HTML
    assert "loadTtsVoices" in HTML
    assert "gen-audio" in HTML
    assert "speakWithBrowser" in HTML
