"""Reglas generales de calidad de respuesta: el dato pedido tiene que estar.

Ningún caso de estos es una pregunta real: cada test describe una familia de
pregunta (duración, precio, cantidad, fecha) y comprueba que la aplicación
repare la respuesta cuando no entrega ese dato, y que no gaste una llamada
extra cuando la respuesta ya está bien.
"""
import iachat.backend as backend
from iachat.answer_quality import (
    looks_truncated,
    quality_gaps,
    refine,
    strip_control_tokens,
    wants_structured_output,
)


def test_template_prefix_is_never_shown_as_an_answer():
    assert strip_control_tokens("<|start|>assistant") == ""
    assert strip_control_tokens("<|start|>assistant\n\nRiver ganó 6 a 1.") == "River ganó 6 a 1."
    assert strip_control_tokens("River ganó 6 a 1.<|end|>") == "River ganó 6 a 1."
    assert strip_control_tokens("Respuesta normal.") == "Respuesta normal."


def test_question_about_duration_answered_with_distances_is_repaired():
    question = "me repetís por favor la duración del viaje de Ituzaingó a El Nono"
    answer = "| Tramo | Distancia |\n| --- | --- |\n| Ruta 19 → Ruta 20 | 80 km |"
    assert quality_gaps(question, answer) == ["falta duración"]
    asked = []

    def ask(instruction):
        asked.append(instruction)
        return "Unas 9 h de viaje, con el último tramo lento."

    assert refine(question, answer, ask) == "Unas 9 h de viaje, con el último tramo lento."
    assert "falta duración" in asked[0]
    assert "primera frase" in asked[0]
    # Pressing for a datum must not invite an invented value.
    assert "nunca inventes" in asked[0]


def test_answer_that_already_gives_the_datum_is_not_repaired():
    asked = []
    answer = "El viaje dura unas 9 h, según la ruta."
    assert quality_gaps("¿cuánto tarda el viaje?", answer) == []
    assert refine("¿cuánto tarda el viaje?", answer, lambda _: asked.append(1) or "otra") == answer
    assert asked == []


def test_price_question_is_repaired_when_no_amount_appears():
    question = "¿cuánto sale el alquiler de la carpa?"
    answer = "El alquiler incluye luz, agua y uso de las parrillas."
    assert quality_gaps(question, answer) == ["falta precio"]
    repaired = refine(question, answer, lambda _: "Sale $ 45.000 por noche.")
    assert repaired == "Sale $ 45.000 por noche."


def test_quantity_question_is_repaired_without_a_number():
    question = "¿cuántas personas entran en la carpa?"
    assert quality_gaps(question, "Depende del tamaño.") == ["falta cantidad"]
    assert refine(question, "Depende del tamaño.", lambda _: "Entran 8 personas.") == "Entran 8 personas."


def test_date_question_is_repaired_when_the_answer_has_no_date():
    question = "¿cuándo es la carrera?"
    assert quality_gaps(question, "Todavía no está confirmado.") == ["falta fecha u hora"]
    repaired = refine(question, "Todavía no está confirmado.", lambda _: "Es el sábado 12 de diciembre.")
    assert repaired == "Es el sábado 12 de diciembre."


def test_open_question_without_a_datum_is_never_repaired():
    question = "contame de qué se trata el camping"
    answer = "Es un camping con parcelas, parrillas y proveeduría."
    assert quality_gaps(question, answer) == []
    assert refine(question, answer, lambda _: "no debería llamarse") == answer


def test_a_worse_repair_keeps_the_original_answer():
    question = "¿cuánto tarda el viaje?"
    answer = "Te cuento el recorrido por tramos y las rutas."
    assert refine(question, answer, lambda _: "Todavía no tengo el dato.") == answer


def test_a_failed_repair_keeps_the_original_answer():
    question = "¿cuánto tarda el viaje?"
    answer = "Te cuento el recorrido por tramos y las rutas."

    def broken(_instruction):
        raise RuntimeError("router_transport_timeout")

    assert refine(question, answer, broken) == answer


def test_truncated_answer_with_the_datum_is_left_to_the_continuation_layer():
    question = "¿cuánto tarda el viaje?"
    answer = "Tarda **9 h"
    asked = []
    refine(question, answer, lambda instruction: asked.append(instruction) or "x")
    assert asked == []
    assert looks_truncated(answer) is True


def test_json_tasks_are_never_repaired():
    messages = [{"role": "system", "content": "Respondé EXCLUSIVAMENTE un objeto JSON válido."},
                {"role": "user", "content": "¿cuánto tarda el viaje?"}]
    assert wants_structured_output(messages) is True
    assert refine("¿cuánto tarda el viaje?", "{\"name\": \"a.txt\", \"content\": \"\"}",
                  lambda _: "no", structured=True) == "{\"name\": \"a.txt\", \"content\": \"\"}"


def test_router_answers_are_checked_and_repaired_once(monkeypatch):
    calls = []

    class Reply:
        status_code = 200

        def __init__(self, text):
            self.body = {"ok": True, "text": text}

        def json(self):
            return self.body

    def fake_post(url, headers, json, timeout):
        calls.append(json)
        if len(calls) == 1:
            return Reply("Ituzaingó → El Nono: 730 km por Ruta 8 y Ruta 19.")
        return Reply("Unas 9 h de viaje.")

    monkeypatch.setattr(backend.httpx, "post", fake_post)
    answer = backend.RouterFirstBackend("https://router.example", token="t").answer(
        [{"role": "user", "content": "¿cuánto tarda el viaje de Ituzaingó a El Nono?"}]
    )
    assert answer == "Unas 9 h de viaje."
    assert len(calls) == 2
    assert "falta duración" in calls[1]["task"]
    assert calls[1]["conversation"][-1]["content"] == calls[1]["task"]


def test_router_keeps_the_answer_when_the_repair_adds_nothing(monkeypatch):
    calls = []

    class Reply:
        status_code = 200
        body = {"ok": True, "text": "Ituzaingó → El Nono: 730 km por Ruta 8 y Ruta 19."}

        def json(self):
            return self.body

    monkeypatch.setattr(backend.httpx, "post", lambda url, headers, json, timeout: calls.append(json) or Reply())
    answer = backend.RouterFirstBackend("https://router.example", token="t").answer(
        [{"role": "user", "content": "¿cuánto tarda el viaje de Ituzaingó a El Nono?"}]
    )
    assert answer == "Ituzaingó → El Nono: 730 km por Ruta 8 y Ruta 19."
    assert len(calls) == 2
