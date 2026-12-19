"""Respuesta por pedazos: contrato SSE de IAchat, apagado hasta que Router lo mande.

Router todavía no puede enviar la respuesta en partes. Estos tests fijan el
contrato de este lado: sin la bandera nada cambia, con la bandera los pedazos se
reenvían y la respuesta final (la revisada por IAchat) siempre gana.
"""
import json

from fastapi.testclient import TestClient
import iachat.app as module
import iachat.backend as backend
from iachat.store import ConversationStore


class _Response:
    def __init__(self, text, content_type):
        self.status_code = 200
        self.headers = {"content-type": content_type}
        self.text = text
        self._payload = {"ok": True, "text": text}

    def json(self):
        return self._payload


class _StreamResponse(_Response):
    """Context manager with lines, like the streaming Router response."""

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def iter_lines(self):
        return iter(self.text.splitlines())


def test_stream_is_off_until_the_flag_is_set(monkeypatch):
    sent = []

    def fake_post(url, **kwargs):
        sent.append(kwargs["json"])
        return _Response("Listo.", "application/json")

    monkeypatch.setattr(backend.httpx, "post", fake_post)
    monkeypatch.delenv("IACHAT_ROUTER_STREAM", raising=False)
    pieces = []
    answer = backend.RouterBackend("http://router:8010", token="t").answer(
        [{"role": "user", "content": "Hola"}], on_delta=pieces.append
    )
    assert answer == "Listo."
    assert pieces == []
    assert all("stream" not in body for body in sent)


def test_router_pieces_are_forwarded_and_the_checked_answer_wins(monkeypatch):
    body = (
        'data: {"delta": "<|start|>assistant"}\n\n'
        'data: {"delta": "Hola"}\n\n'
        'data: {"done": true, "finish_reason": "stop"}\n\n'
        "data: [DONE]\n\n"
    )
    monkeypatch.setattr(
        backend.httpx, "stream",
        lambda *args, **kwargs: _StreamResponse(body, "text/event-stream"),
    )
    monkeypatch.setenv("IACHAT_ROUTER_STREAM", "1")
    pieces = []
    answer = backend.RouterBackend("http://router:8010", token="t").answer(
        [{"role": "user", "content": "Hola"}], on_delta=pieces.append
    )
    # The pieces are a preview; the returned answer is the cleaned text.
    assert pieces == ["<|start|>assistant", "Hola"]
    assert answer == "Hola"


def test_flag_on_with_a_plain_json_answer_falls_back(monkeypatch):
    monkeypatch.setenv("IACHAT_ROUTER_STREAM", "1")
    monkeypatch.setattr(
        backend.httpx, "post",
        lambda url, **kwargs: _Response("Listo.", "application/json"),
    )
    monkeypatch.setattr(
        backend.httpx, "stream",
        lambda *args, **kwargs: _StreamResponse("Listo.", "application/json"),
    )
    pieces = []
    answer = backend.RouterBackend("http://router:8010", token="t").answer(
        [{"role": "user", "content": "Hola"}], on_delta=pieces.append
    )
    assert answer == "Listo."
    assert pieces == []


def test_one_object_stream_answer_is_used(monkeypatch):
    body = 'data: {"ok": true, "text": "Hola"}\n\ndata: [DONE]\n\n'
    monkeypatch.setattr(
        backend.httpx, "stream",
        lambda *args, **kwargs: _StreamResponse(body, "text/event-stream"),
    )
    monkeypatch.setenv("IACHAT_ROUTER_STREAM", "1")
    pieces = []
    answer = backend.RouterBackend("http://router:8010", token="t").answer(
        [{"role": "user", "content": "Hola"}], on_delta=pieces.append
    )
    assert answer == "Hola"
    assert pieces == []


def test_broken_stream_asks_again_as_one_response(monkeypatch):
    """A stream without pieces must not lose the turn: ask the same thing once."""
    calls = []

    class Plain:
        status_code = 200
        headers = {"content-type": "application/json"}
        text = ""

        def json(self):
            return {"ok": True, "text": "Listo."}

    def fake_post(url, **kwargs):
        calls.append(kwargs.get("json") or {})
        return Plain()

    def fake_stream(method, url, **kwargs):
        calls.append(kwargs.get("json") or {})
        return _StreamResponse('data: {"delta": ""}\n\n', "text/event-stream")

    monkeypatch.setattr(backend.httpx, "post", fake_post)
    monkeypatch.setattr(backend.httpx, "stream", fake_stream)
    monkeypatch.setenv("IACHAT_ROUTER_STREAM", "1")
    answer = backend.RouterBackend("http://router:8010", token="t").answer(
        [{"role": "user", "content": "Hola"}], on_delta=lambda piece: None
    )
    assert answer == "Listo."
    assert len(calls) == 2
    assert calls[0].get("stream") is True
    assert "stream" not in calls[1]


class _StreamingBackend:
    """Fake backend that sends pieces, like Router will when it supports them."""

    STREAMS_ANSWER = True

    def answer(self, messages, images=None, on_delta=None):
        for piece in ("Hola, ", "¿qué tal?"):
            if on_delta:
                on_delta(piece)
        return "Hola, ¿qué tal?"


def test_chat_stream_sends_pieces_then_the_final_answer(monkeypatch, tmp_path):
    previous_store = module.store
    try:
        module.store = ConversationStore(str(tmp_path / "stream.db"))
        monkeypatch.setattr(module, "_signed_user", lambda cookie: "test")
        monkeypatch.setattr(module, "get_backend", lambda: _StreamingBackend())
        response = TestClient(module.app).post(
            "/api/chat/stream", json={"text": "Hola"}
        )
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        events = [
            json.loads(line[5:].strip())
            for line in response.text.splitlines()
            if line.startswith("data:")
        ]
        deltas = [event["delta"] for event in events if "delta" in event]
        done = [event for event in events if event.get("done")]
        assert "".join(deltas) == "Hola, ¿qué tal?"
        assert len(done) == 1
        assert done[0]["answer"] == "Hola, ¿qué tal?"
        stored = module.store.get(done[0]["conversation_id"], "test")
        assert [message["role"] for message in stored] == ["user", "assistant"]
    finally:
        module.store = previous_store
