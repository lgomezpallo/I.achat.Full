"""Exact word count answers come from IAchat, not from model guessing."""
from fastapi.testclient import TestClient

from iachat import app as app_module
from iachat import web_research
from iachat.gap_research import followup_query
from iachat.store import ConversationStore
from iachat.web_planner import plan_web_lookup
from iachat.word_count import (
    count_note,
    count_words,
    is_word_count_question,
    local_answer,
)


def test_count_question_forms_are_recognized():
    assert is_word_count_question("¿Cuántas palabras tiene tu respuesta anterior?")
    assert is_word_count_question("Contame el número de palabras de tu respuesta")
    assert is_word_count_question("Contá las palabras de la respuesta anterior")
    assert not is_word_count_question("Necesito un texto de 100 palabras")
    assert not is_word_count_question("Contame un cuento de 100 palabras")


def test_local_answer_counts_previous_assistant_message():
    history = [
        {"role": "user", "content": "Escribime algo"},
        {"role": "assistant", "content": "Uno dos tres cuatro cinco."},
    ]
    assert count_words(history[1]["content"]) == 5
    assert local_answer(history, "¿Cuántas palabras tiene?") == \
        "Mi respuesta anterior tiene exactamente 5 palabras."
    assert local_answer(history, "¿Cuántas palabras tiene mi mensaje?") == \
        "Tu mensaje anterior tiene exactamente 2 palabras."


def test_count_mixed_with_edit_gives_note_to_model():
    history = [{"role": "assistant", "content": "Uno dos tres cuatro."}]
    question = "¿Cuántas palabras tiene? Acortala a dos palabras."
    assert local_answer(history, question) is None
    note = count_note(history, question)
    assert "exactamente 4 palabras" in note
    assert "herramienta para contar palabras" in note


def test_word_count_question_skips_web_and_extra_searches():
    question = "¿Cuántas palabras tiene tu respuesta anterior?"
    plan = plan_web_lookup(question)
    assert (plan.action, plan.reason) == ("answer", "word_count")
    assert followup_query(question, "No tengo una herramienta para contar palabras.") == ""


def test_chat_answers_word_count_exactly_without_model(monkeypatch):
    app_module.store = ConversationStore(":memory:")
    monkeypatch.setattr(app_module, "_signed_user", lambda cookie: "admin")
    searches = []
    calls = []

    class Backend:
        def answer(self, messages):
            calls.append(messages)
            return "Uno dos tres cuatro cinco."

    monkeypatch.setattr(app_module, "get_backend", lambda: Backend())
    monkeypatch.setattr(
        web_research, "web_evidence_with_pages",
        lambda query, **kwargs: searches.append(query) or "EVIDENCIA_WEB",
    )
    client = TestClient(app_module.app, base_url="https://testserver")
    first = client.post("/api/chat", json={"text": "Escribime una frase corta"})
    assert first.status_code == 200
    conversation_id = first.json()["conversation_id"]
    second = client.post("/api/chat", json={
        "conversation_id": conversation_id,
        "text": "¿Cuántas palabras tiene tu respuesta anterior?",
    })
    assert second.status_code == 200
    assert second.json()["answer"] == "Mi respuesta anterior tiene exactamente 5 palabras."
    assert len(calls) == 1
    assert searches == []
