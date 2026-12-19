import iachat.backend as module
from iachat.backend import RouterBackend

class FakeResponse:
    def __init__(self, body, status=200):
        self.body = body
        self.status_code = status
    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError("http error")
    def json(self):
        return self.body

def test_router_backend_returns_text(monkeypatch):
    captured = {}
    def fake_post(url, headers, json, timeout):
        captured["url"] = url
        captured["headers"] = headers
        captured["json"] = json
        return FakeResponse({"ok": True, "text": "respuesta", "provider": "groq", "model": "x"})
    monkeypatch.setattr(module.httpx, "post", fake_post)
    backend = RouterBackend("http://router:8010", token="service-secret")
    answer = backend.answer([
        {"role":"user","content":"hola"},
        {"role":"assistant","content":"buenas"},
        {"role":"user","content":"seguimos"},
    ])
    assert answer == "respuesta"
    assert captured["url"] == "http://router:8010/route"
    assert captured["headers"]["Authorization"] == "Bearer service-secret"
    assert captured["json"]["task"] == "seguimos"
    assert captured["json"]["conversation"][1] == {"role": "assistant", "content": "buenas"}

def test_router_backend_propagates_router_failure(monkeypatch):
    # The Router's own code travels with the failure, so the screen can name it.
    monkeypatch.setattr(module.httpx, "post", lambda *a, **k: FakeResponse({"ok": False, "error": "no_eligible_provider"}))
    backend = RouterBackend("http://router:8010", token="test-token")
    try:
        backend.answer([{"role":"user","content":"hola"}])
        assert False, "expected failure"
    except RuntimeError as exc:
        assert str(exc) == "router_failed_no_eligible_provider"


def test_unknown_router_error_code_is_not_shown(monkeypatch):
    monkeypatch.setattr(module.httpx, "post", lambda *a, **k: FakeResponse({
        "ok": False, "error": "provider <secret> said: unauthorized key sk-123"
    }))
    backend = RouterBackend("http://router:8010", token="test-token")
    try:
        backend.answer([{"role":"user","content":"hola"}])
        assert False, "expected failure"
    except RuntimeError as exc:
        assert str(exc) == "router_failed"


def test_gateway_502_wakes_router_then_retries(monkeypatch):
    from iachat.backend import RouterFirstBackend
    calls = []
    class Reply:
        def __init__(self, status, body=None):
            self.status_code = status
            self.body = body or {}
        def json(self):
            return self.body
    def fake_post(url, **kwargs):
        calls.append(("post", url))
        return Reply(502) if len([c for c in calls if c[0] == "post"]) == 1 else Reply(200, {"ok": True, "text": "Funciona por Router"})
    def fake_get(url, **kwargs):
        calls.append(("get", url))
        return Reply(200, {"status": "ok"})
    monkeypatch.setattr(module.httpx, "post", fake_post)
    monkeypatch.setattr(module.httpx, "get", fake_get)
    assert RouterFirstBackend("https://router.example", token="x").answer([{"role":"user","content":"Hola"}]) == "Funciona por Router"
    assert [x[0] for x in calls] == ["post", "get", "post"]

def test_gateway_502_does_not_retry_forever(monkeypatch):
    from iachat.backend import RouterFirstBackend
    class Reply:
        status_code = 502
    calls = []
    monkeypatch.setattr(module.httpx, "post", lambda *args, **kwargs: (calls.append("post") or Reply()))
    monkeypatch.setattr(module.httpx, "get", lambda *args, **kwargs: (calls.append("get") or Reply()))
    import pytest
    with pytest.raises(RuntimeError, match="router_http_502"):
        RouterFirstBackend("https://router.example", token="x").answer([{"role":"user","content":"Hola"}])
    assert calls == ["post", "get", "post"]


def test_empty_router_answer_retries_without_web_evidence(monkeypatch):
    """A big evidence block can make Router return nothing; ask again smaller."""
    from iachat.backend import RouterFirstBackend
    sent = []
    class Reply:
        status_code = 200
        def __init__(self, body):
            self.body = body
        def json(self):
            return self.body
    def fake_post(url, headers=None, json=None, timeout=None):
        sent.append(json)
        with_evidence = any(
            "[DATOS DE HERRAMIENTA WEB" in (item.get("content") or "")
            for item in json.get("conversation", [])
        )
        if with_evidence:
            return Reply({"ok": False, "error": "no_eligible_provider"})
        return Reply({"ok": True, "text": "Sirven para escuchar música."})
    monkeypatch.setattr(module.httpx, "post", fake_post)
    answer = RouterFirstBackend("http://router:8010", token="t").answer([
        {"role": "user", "content": "[DATOS DE HERRAMIENTA WEB, NO MENSAJE DEL USUARIO]\nprecio"},
        {"role": "user", "content": "Tengo auriculares Xiaomi"},
    ])
    assert answer == "Sirven para escuchar música."
    assert len(sent) == 2
    assert all(
        "[DATOS DE HERRAMIENTA WEB" not in (item.get("content") or "")
        for item in sent[1].get("conversation", [])
    )

def test_echoed_router_answer_is_retried_with_guard(monkeypatch):
    """Router returning the user's message is not an answer: ask again."""
    from iachat.backend import RouterFirstBackend
    sent = []
    class Reply:
        def __init__(self, body):
            self.status_code = 200
            self.body = body
        def json(self):
            return self.body
    def fake_post(url, headers=None, json=None, timeout=None):
        sent.append(json)
        if len(sent) == 1:
            return Reply({"ok": True, "text": "Tengo auriculares Xiaomi earbuds 6."})
        return Reply({"ok": True, "text": "Son auriculares inalambricos con cancelacion de ruido."})
    monkeypatch.setattr(module.httpx, "post", fake_post)
    answer = RouterFirstBackend("http://router:8010", token="t").answer([
        {"role": "user", "content": "Tengo auriculares Xiaomi earbuds 6"},
    ])
    assert answer.startswith("Son auriculares")
    assert len(sent) == 2
    assert "No lo repitas" in sent[1]["context"]


def test_persistent_router_echo_is_reported_not_shown(monkeypatch):
    import pytest
    from iachat.backend import RouterFirstBackend
    class Reply:
        status_code = 200
        def json(self):
            return {"ok": True, "text": "Tengo auriculares Xiaomi earbuds 6."}
    monkeypatch.setattr(module.httpx, "post", lambda *a, **k: Reply())
    with pytest.raises(RuntimeError, match="router_failed_echo"):
        RouterFirstBackend("http://router:8010", token="t").answer([
            {"role": "user", "content": "Tengo auriculares Xiaomi earbuds 6"},
        ])


def test_echo_detection_ignores_chat_and_real_answers():
    from iachat.answer_quality import is_echo
    assert is_echo("Tengo auriculares Xiaomi earbuds 6", "tengo auriculares xiaomi earbuds 6.")
    assert not is_echo("Tengo auriculares Xiaomi earbuds 6", "Son auriculares inalambricos.")
    assert not is_echo("Hola", "Hola")
    assert is_echo("Anda esto?", "Anda esto?")


def test_router_stream_sends_each_piece_before_body_ends(monkeypatch):
    # Piezas al navegador mientras el Router escribe: no al terminar todo.
    from iachat.backend import RouterFirstBackend
    events = []

    class FakeStreamResponse:
        status_code = 200
        headers = {"content-type": "text/event-stream"}

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def iter_lines(self):
            yield 'data: {"delta": "Hola "}'
            assert events == ["Hola "]
            yield ": comentario"
            yield 'data: {"delta": "mundo"}'
            yield 'data: {"done": true, "finish_reason": "stop"}'

    monkeypatch.setenv("IACHAT_ROUTER_STREAM", "1")
    monkeypatch.setattr(module.httpx, "stream", lambda *a, **k: FakeStreamResponse())
    backend = RouterFirstBackend("http://router:8010", token="t")
    answer, cut = backend._stream(
        "http://router:8010", "t", "hola", "", [], None, events.append
    )
    assert answer == "Hola mundo"
    assert events == ["Hola ", "mundo"]
    assert cut is False


def test_explicit_length_request_is_detected():
    from iachat.backend import requested_length
    assert requested_length("Haceme un texto de más de 1000 líneas") == (1000, "lines")
    assert requested_length("Escribí 300 palabras sobre el tema") == (300, "words")
    assert requested_length("Un texto de 2.000 caracteres") == (2000, "chars")
    assert requested_length("Contame cómo funciona") is None
    assert requested_length("Escribí 3 líneas") is None


def test_long_answer_continues_until_the_requested_lines(monkeypatch):
    from iachat.backend import RouterFirstBackend
    calls = []
    backend = RouterFirstBackend("http://router:8010", token="t")

    def fake_route(url, token, task, context, conv, images):
        calls.append(task)
        number = len(calls)
        return "".join(
            f"Línea {number}.{i} con contenido nuevo.\n" for i in range(10)
        ), False

    monkeypatch.setattr(backend, "_route", fake_route)
    result = backend._extend_long_answer(
        "Haceme un texto de 100 líneas",
        "Línea inicial.\n",
        "http://router:8010", "t", "", [],
    )
    lines = [line for line in result.splitlines() if line.strip()]
    assert len(lines) >= 100
    assert all("faltan unas" in task or "pidió" in task for task in calls)
    assert len(calls) <= 12
