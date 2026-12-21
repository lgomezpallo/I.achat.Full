"""Local exact tools: calculator, dates and text statistics."""
from datetime import datetime
from fastapi.testclient import TestClient

from iachat import app as app_module
from iachat import web_research
from iachat.gap_research import followup_query
from iachat.store import ConversationStore
from iachat.tools import TZ, calc_answer, date_answer, stats_answer
from iachat.web_planner import plan_web_lookup


def test_calculator_solves_basic_and_percent_expressions():
    assert calc_answer("¿Cuánto es 23 * 7 + 15?") == "El resultado de 23 * 7 + 15 es 176."
    assert "1.050" in calc_answer("cuánto es el 21% de 5000")
    assert calc_answer("calculá 2 más 2 por 3") == "El resultado de 2 más 2 por 3 es 8."
    assert "2,5" in calc_answer("cuanto es 10 entre 4")
    assert calc_answer("cuánto es 2+2+") is None


def test_calculator_rejects_unsafe_expressions():
    assert calc_answer("cuánto es __import__('os').system('ls')") is None
    assert calc_answer("cuánto es 9**999999") is None
    assert calc_answer("cuánto es 1/0") is None


def test_dates_now_countdowns_and_age():
    now = datetime(2026, 12, 21, 14, 35, tzinfo=TZ)
    assert date_answer("¿Qué hora es?", now=now) == \
        "Son las 14:35 (hora de Argentina). Hoy es lunes 21 de diciembre de 2026."
    assert date_answer("¿Qué día es hoy?", now=now) == "Hoy es lunes 21 de diciembre de 2026."
    assert date_answer("¿Cuántos días faltan para el 25 de diciembre de 2026?", now=now) == \
        "Faltan 4 días para el 25 de diciembre de 2026."
    assert date_answer("¿Cuántos días hay entre el 1/1/2026 y el 15/3/2026?", now=now) == \
        "Hay 73 días entre el 1 de enero de 2026 y el 15 de marzo de 2026."
    assert "36 años" in date_answer("¿Cuántos años tengo si nací el 10 de mayo de 1990?", now=now)


def test_text_stats_use_previous_answer():
    history = [{"role": "assistant", "content": "Uno dos tres.\n\nCuatro cinco."}]
    assert stats_answer(history, "¿Cuántos caracteres tiene tu respuesta?") == \
        "El texto anterior tiene 28 caracteres (contando espacios)."
    assert stats_answer(history, "¿Cuántos párrafos tiene tu respuesta?") == \
        "El texto anterior tiene 2 párrafos."
    assert stats_answer(history, "¿Cuánto tarda en leerse tu respuesta?") == \
        "El texto anterior tiene 5 palabras: se lee en menos de 1 minuto."


def test_tool_questions_skip_web_and_extra_searches():
    for question, reason in (
        ("¿Cuánto es 23 * 7 + 15?", "local_tool"),
        ("¿Cuántos días faltan para el 25 de diciembre?", "local_tool"),
        ("¿Qué hora es?", "local_tool"),
    ):
        plan = plan_web_lookup(question)
        assert (plan.action, plan.reason) == ("answer", reason)
        assert followup_query(question, "No tengo herramienta para eso.") == ""


def test_chat_answers_calculator_without_model(monkeypatch):
    app_module.store = ConversationStore(":memory:")
    monkeypatch.setattr(app_module, "_signed_user", lambda cookie: "admin")
    searches = []
    calls = []

    class Backend:
        def answer(self, messages):
            calls.append(messages)
            return "respuesta del modelo"

    monkeypatch.setattr(app_module, "get_backend", lambda: Backend())
    monkeypatch.setattr(
        web_research, "web_evidence_with_pages",
        lambda query, **kwargs: searches.append(query) or "EVIDENCIA_WEB",
    )
    client = TestClient(app_module.app, base_url="https://testserver")
    response = client.post("/api/chat", json={"text": "¿Cuánto es 23 * 7 + 15?"})
    assert response.status_code == 200
    assert response.json()["answer"] == "El resultado de 23 * 7 + 15 es 176."
    assert calls == [] and searches == []
