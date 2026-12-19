"""The app searches again when its own answer says a detail is missing."""
from fastapi.testclient import TestClient

from iachat import app as app_module
from iachat import web_research
from iachat.gap_research import (
    admits_missing_detail,
    better_after_search,
    followup_query,
    is_thin,
    more_useful,
    requested_search,
    strip_search_request,
    widen_query,
)
from iachat.store import ConversationStore


def test_hedge_phrases_are_detected():
    assert admits_missing_detail("No he podido verificar la formación de River.")
    assert admits_missing_detail("No tengo información actualizada del partido.")
    assert admits_missing_detail("El dato quedó sin confirmar.")
    assert admits_missing_detail("No pude encontrar el listado.")
    assert not admits_missing_detail("River juega a las 19 en La Plata.")


def test_offer_to_search_counts_as_a_missing_detail():
    answer = ("No tengo información verificada sobre ese modelo en mi base de datos "
              "actual, así que si necesitas detalles, decilo y lo buscaré.")
    assert admits_missing_detail(answer)
    assert followup_query("Tengo los auriculares Xiaomi earbuds 6", answer) == \
        "Tengo los auriculares Xiaomi earbuds 6"


def test_plain_answer_asks_for_no_extra_search():
    assert followup_query("¿Cuándo juega River?", "River juega hoy a las 19.") == ""


def test_hedged_answer_researches_the_user_question():
    question = "Se sabe la formación de River para hoy?"
    assert followup_query(question, "No pude confirmar la formación.") == question


def test_model_requested_query_is_preferred_and_never_shown():
    answer = "La final es hoy a las 19.\nBUSCAR: formación River Rosario Central final Clausura"
    assert requested_search(answer) == "formación River Rosario Central final Clausura"
    assert followup_query("¿Formación?", answer) == "formación River Rosario Central final Clausura"
    cleaned = strip_search_request(answer)
    assert "BUSCAR" not in cleaned
    assert cleaned == "La final es hoy a las 19."


def test_inline_search_marker_is_read_and_removed():
    answer = (
        "No se pudo confirmar con fuentes disponibles. Lo más útil que sé es que "
        "sirven para audio en general. BUSCAR: consulta más específica"
    )
    assert requested_search(answer) == "consulta más específica"
    cleaned = strip_search_request(answer)
    assert "BUSCAR" not in cleaned
    assert cleaned.endswith("en general.")
    # The marker echoes the instruction, so the user's words are searched.
    assert followup_query("Tengo unos auriculares Xiaomi", answer) == \
        "Tengo unos auriculares Xiaomi"


def test_ordinary_prose_that_says_buscar_is_left_alone():
    answer = "Para llegar, buscá en el mapa del estadio."
    assert requested_search(answer) == ""
    assert strip_search_request(answer) == answer


def test_retry_is_kept_only_when_it_hedges_less():
    hedged = "No he podido verificar la formación del equipo para hoy."
    good = "River forma con Armani; Montiel, Martínez y Díaz atrás; la final es hoy a las 19."
    assert better_after_search(hedged, good) is True
    assert better_after_search(hedged, "No pude confirmar el once inicial de River.") is False
    assert better_after_search(hedged, "Corto.") is False


def test_a_longer_answer_with_the_same_caveat_still_counts_as_progress():
    hedged = "No tengo información verificada sobre ese modelo; si querés, lo busco."
    richer = (
        "Los Earbuds 6 son inalámbricos, se emparejan desde la app del teléfono y "
        "el estuche carga por USB-C. La duración típica ronda las 30 horas con el "
        "estuche y el cuidado se reduce a limpiar la rejilla. No tengo el precio "
        "local verificado."
    )
    assert more_useful(richer, hedged) is True
    assert more_useful(hedged, hedged) is False
    assert more_useful("No tengo información.", hedged) is False


def test_each_extra_search_asks_for_more_than_the_one_before():
    question = "Tengo los auriculares Xiaomi earbuds 6"
    assert widen_query(question, 1) == question
    assert "características" in widen_query(question, 2)
    assert widen_query(question, 2) != widen_query(question, 3)


def test_an_answer_that_helps_with_nothing_is_a_missing_detail():
    """The check is structural, so it works for any topic, not one product."""
    question = "Tengo los auriculares Xiaomi earbuds 6"
    assert is_thin("Depende del modelo que tengas.", question)
    assert is_thin("No sabría decirte.", question)
    assert is_thin("No puedo ayudarte con eso.", question)
    assert admits_missing_detail("Depende del modelo.", question)
    # A question back is a step forward, not an empty answer.
    assert not is_thin("¿Qué modelo es?", question)
    assert followup_query(question, "Depende del modelo.") == question
    # Any topic: a place, a procedure, a person.
    assert followup_query("Necesito hacer el trámite de la licencia", "No sé.") == \
        "Necesito hacer el trámite de la licencia"
    # A useful answer keeps its figure and its caveat.
    assert not is_thin("Dan unas 30 horas con el estuche y cargan por USB-C.", question)


def test_chat_is_never_worth_a_search_and_a_short_answer_is_fine():
    assert not is_thin("De nada, que lo disfrutes.", "gracias")
    assert followup_query("gracias", "No tengo información.") == ""
    assert followup_query("ok", "Depende.") == ""


def _client(monkeypatch, answers, searches):
    app_module.store = ConversationStore(":memory:")
    monkeypatch.setattr(app_module, "_signed_user", lambda cookie: "admin")

    class Backend:
        def answer(self, messages):
            return answers.pop(0) if answers else answers_default

    answers_default = "Respuesta de prueba final con el dato pedido."
    monkeypatch.setattr(app_module, "get_backend", lambda: Backend())
    monkeypatch.setattr(
        web_research, "web_evidence_with_pages",
        lambda query, **kwargs: searches.append(query) or "EVIDENCIA_WEB",
    )
    return TestClient(app_module.app, base_url="https://testserver")


def test_chat_searches_again_before_keeping_a_hedged_answer(monkeypatch):
    searches = []
    client = _client(monkeypatch, [
        "No he podido verificar la formación de River para hoy.",
        "River forma con Armani; la final del Clausura es hoy a las 19 en La Plata.",
    ], searches)
    response = client.post("/api/chat", json={
        "text": "Se sabe la formación de River para hoy?",
    })
    assert response.status_code == 200
    question = "Se sabe la formación de River para hoy?"
    # The plan searches with the user's own words, and the answer's own hedge
    # triggers one more search with the same query.
    assert searches == [question, question]
    answer = response.json()["answer"]
    assert "Armani" in answer
    assert "No he podido" not in answer


def test_chat_searches_when_the_answer_admits_no_data_without_a_plan(monkeypatch):
    """A plain statement gets a search too, if the answer says it lacks the data."""
    searches = []
    question = "Tengo los auriculares Xiaomi earbuds 6"
    client = _client(monkeypatch, [
        "No tengo información verificada sobre ese modelo en mi base de datos; "
        "si querés, te la busco.",
        "Los Xiaomi Earbuds 6 son inalámbricos, con cancelación de ruido y hasta "
        "36 horas de uso con el estuche.",
    ], searches)
    response = client.post("/api/chat", json={"text": question})
    assert response.status_code == 200
    # The local plan searches first; the hedged answer then searches again.
    assert searches == [question, question]
    assert "cancelación de ruido" in response.json()["answer"]


def test_chat_does_not_keep_an_answer_that_only_says_it_depends(monkeypatch):
    """A statement goes to the planner, and a thin answer is searched again."""
    searches = []
    question = "Tengo los auriculares Xiaomi earbuds 6"
    client = _client(monkeypatch, [
        "Depende del modelo que tengas.",
        "Se emparejan desde la app, el estuche carga por USB-C y dan unas 30 horas.",
    ], searches)
    response = client.post("/api/chat", json={"text": question})
    assert response.status_code == 200
    # One search for the plan, one more for the answer that only said "depende".
    assert searches == [question, question]
    assert "USB-C" in response.json()["answer"]


def test_chat_keeps_searching_until_the_answer_says_something(monkeypatch):
    """One failed retry is not the end: a second search with more detail runs."""
    searches = []
    question = "Tengo los auriculares Xiaomi earbuds 6"
    client = _client(monkeypatch, [
        "No tengo información verificada sobre ese modelo.",
        "No pude confirmar los detalles del modelo.",
        "Se emparejan desde la app, el estuche carga por USB-C y la batería ronda "
        "las 30 horas con estuche. Limpiá la rejilla cada tanto.",
    ], searches)
    response = client.post("/api/chat", json={"text": question})
    assert response.status_code == 200
    assert searches == [question, question, widen_query(question, 2)]
    answer = response.json()["answer"]
    assert "USB-C" in answer and "No pude confirmar" not in answer


def test_writing_request_does_not_trigger_more_searches():
    from iachat.gap_research import followup_query
    question = "Necesito un texto de la historia del rock progresivo de 1000 palabras"
    answer = "No logré encontrar un texto de la historia del rock progresivo con más de 1000 palabras en esta búsqueda."
    assert followup_query(question, answer) == ""
