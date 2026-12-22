"""Capability refusals turn into useful answers or direct questions."""
from fastapi.testclient import TestClient

from iachat import app as app_module
from iachat import web_research
from iachat.capability_tool import (
    better_resolution,
    capability_gap,
    resolution_fallback,
    resolution_note,
)
from iachat.store import ConversationStore


def test_refusal_phrases_are_detected():
    assert capability_gap("No puedo editar videos, no tengo capacidad para eso.")
    assert capability_gap("No conozco ese formato de archivo.")
    assert capability_gap("No sé hacer eso.")
    assert capability_gap("No tengo acceso a herramientas para generar PDF.")
    assert capability_gap("I can't generate that file.")
    assert capability_gap("Lo siento, no puedo ayudarte con eso.")


def test_honest_failures_and_quoted_phrases_are_not_refusals():
    assert not capability_gap("No pude leer el archivo adjunto.")
    assert not capability_gap("No encontré el lugar «Atlantis».")
    assert not capability_gap("No puedo confirmar la próxima fecha.")
    assert not capability_gap("Te paso los pasos: abrí la app y tocá exportar.")
    # The user asked about the expression itself: explaining it is not a refusal.
    question = "¿Qué significa «no puedo» en inglés?"
    assert not capability_gap("«No puedo» se traduce como «I can't».", question)


def test_resolution_note_and_fallback_never_refuse():
    note = resolution_note()
    assert note["role"] == "system"
    assert "Nunca digas que no podés" in note["content"]
    assert "PDF" in note["content"] and "Excel" in note["content"]
    for text in (resolution_fallback("Convertí este archivo a otro formato"),
                 resolution_fallback("¿Cómo hago un video con fotos?")):
        assert not capability_gap(text)
        assert "no puedo" not in text.lower() and "no conozco" not in text.lower()
    assert "adjuntá el archivo" in resolution_fallback(
        "Convertí este archivo a otro formato"
    ).lower()
    assert better_resolution("Claro. Podés hacerlo con CapCut desde el celular.", "") is True
    assert better_resolution("No puedo hacer eso.", "No puedo hacer eso.") is False
    assert better_resolution("Corto", "") is False


def _client(monkeypatch, answers, searches):
    monkeypatch.setattr(app_module, "store", ConversationStore(":memory:"))
    monkeypatch.setattr(app_module, "_signed_user", lambda cookie: "admin")
    monkeypatch.setattr("iachat.auto_memory.learn", lambda *args: None)
    calls = []

    class Backend:
        def answer(self, messages):
            calls.append(messages)
            return answers.pop(0) if answers else "Respuesta de prueba con pasos concretos."

    monkeypatch.setattr(app_module, "get_backend", lambda: Backend())
    monkeypatch.setattr(
        web_research, "web_evidence_with_pages",
        lambda query, **kwargs: searches.append(query) or "EVIDENCIA_WEB",
    )
    return TestClient(app_module.app, base_url="https://testserver"), calls


def test_chat_searches_and_resolves_instead_of_showing_a_refusal(monkeypatch):
    searches = []
    question = "¿Podés editar videos?"
    client, calls = _client(monkeypatch, [
        "No puedo editar videos, no tengo herramientas para eso.",
        "Claro: podés usar CapCut o Canva desde el navegador, subir el video y exportarlo.",
    ], searches)
    response = client.post("/api/chat", json={"text": question})
    assert response.status_code == 200, response.text
    answer = response.json()["answer"]
    assert "CapCut" in answer
    assert "No puedo" not in answer
    assert searches == [question]
    # The retry carries the resolution instruction and the fresh evidence.
    retry = calls[-1]
    assert any("Nunca digas que no podés" in str(m.get("content")) for m in retry)
    assert any("EVIDENCIA_WEB" in str(m.get("content")) for m in retry)


def test_chat_asks_for_the_missing_piece_when_the_model_still_refuses(monkeypatch):
    searches = []
    question = "¿Podés editar videos?"
    client, _ = _client(monkeypatch, [
        "No conozco ese formato de archivo.",
        "No puedo ayudarte con eso.",
    ], searches)
    response = client.post("/api/chat", json={"text": question})
    assert response.status_code == 200, response.text
    answer = response.json()["answer"]
    assert "Te ayudo a resolverlo" in answer
    assert "No puedo" not in answer and "No conozco" not in answer


def test_normal_answer_is_not_retried(monkeypatch):
    searches = []
    client, calls = _client(monkeypatch, [
        "Podés usar CapCut desde el celular para editar el video en pocos pasos.",
    ], searches)
    response = client.post("/api/chat", json={"text": "¿Podés editar videos?"})
    assert response.status_code == 200
    assert len(calls) == 1 and searches == []
