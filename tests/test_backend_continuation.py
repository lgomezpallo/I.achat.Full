import iachat.backend as module
from iachat.backend import RouterFirstBackend, _join_continuation, _looks_truncated


class Reply:
    def __init__(self, text, status=200, ok=True):
        self.status_code = status
        self.body = {"ok": ok, "text": text}

    def json(self):
        return self.body


def run(monkeypatch, texts, ok=False):
    """Serve one Router reply per call and return the captured requests."""
    calls = []

    def fake_post(url, headers, json, timeout):
        calls.append({"url": url, "json": json})
        if ok and len(calls) == 2:
            return Reply("", ok=False)
        return Reply(texts[len(calls) - 1])

    monkeypatch.setattr(module.httpx, "post", fake_post)
    # A neutral question: these tests cover the continuation layer, and an
    # answer-level datum check would add its own call (see test_answer_quality).
    answer = RouterFirstBackend("https://router.example", token="t").answer(
        [{"role": "user", "content": "Contame el itinerario del viaje."}]
    )
    return answer, calls


def test_answer_that_stops_mid_bold_is_completed(monkeypatch):
    texts = ['**Ituzaingó → Camping "Casas', "Casas Viejas (El Nono). ≈ 9 h de viaje.**"]
    answer, calls = run(monkeypatch, texts)
    assert answer == '**Ituzaingó → Camping "Casas Viejas (El Nono). ≈ 9 h de viaje.**'
    assert len(calls) == 2
    continuation = calls[1]["json"]
    assert continuation["task"] == module.CONTINUATION_PROMPT
    assert continuation["conversation"][-2] == {"role": "assistant", "content": texts[0]}
    assert continuation["conversation"][-1] == {"role": "user", "content": module.CONTINUATION_PROMPT}


def test_finished_answer_is_sent_once(monkeypatch):
    answer, calls = run(monkeypatch, ["Tarda alrededor de 9 h, con el último tramo lento."])
    assert answer == "Tarda alrededor de 9 h, con el último tramo lento."
    assert len(calls) == 1


def test_answer_ending_in_a_number_is_not_treated_as_cut(monkeypatch):
    answer, calls = run(monkeypatch, ["Total: **9**"])
    assert answer == "Total: **9**"
    assert len(calls) == 1


def test_failed_continuation_keeps_the_original_answer(monkeypatch):
    answer, calls = run(monkeypatch, ['**Ituzaingó → Camping "Casas'], ok=True)
    assert answer == '**Ituzaingó → Camping "Casas'
    assert len(calls) == 2


def test_continuations_are_capped_at_two_rounds(monkeypatch):
    # The open marker never closes, so every round still looks cut.
    answer, calls = run(monkeypatch, ["**a", "continuación", "más", "sobra"])
    assert len(calls) == 3
    assert answer == "**a continuación más"


def test_truncation_signal_requires_an_open_marker():
    assert _looks_truncated('**Ituzaingó → Camping "Casas') is True
    assert _looks_truncated("Respuesta completa.") is False
    assert _looks_truncated("Termina con un número: 42") is False
    assert _looks_truncated("") is False


def test_table_row_cut_mid_cell_is_completed(monkeypatch):
    # Real case from the app: the answer died inside the last table row.
    cut = "| Ruta 19 → Ruta 20 (Río Cuarto → El Nono) | 80 km | 90 km/h ("
    texts = [cut, "unos 9 h en total, con el último tramo lento)."]
    answer, calls = run(monkeypatch, texts)
    assert len(calls) == 2
    assert answer == cut + "unos 9 h en total, con el último tramo lento)."


def test_table_cut_inside_the_row_without_brackets_is_completed(monkeypatch):
    cut = "| Ruta 19 → Ruta 20 | 80 km | 90 km/h"
    assert _looks_truncated(cut) is True
    answer, calls = run(monkeypatch, [cut, "| 9 h |"])
    assert answer == cut + " | 9 h |"
    assert len(calls) == 2


def test_complete_table_is_not_treated_as_cut():
    assert _looks_truncated("| Tramo | Distancia |\n| --- | --- |\n| Ruta 19 → Ruta 20 | 80 km |") is False
    assert _looks_truncated("Tarda unas 9 h (según la ruta).") is False
    assert _looks_truncated("Cita textual: «usá (paréntesis» como ejemplo.") is False


def test_answer_shape_guidance_requests_the_number_first(monkeypatch):
    _, calls = run(monkeypatch, ["Tarda unas 9 h."])
    context = calls[0]["json"]["context"]
    assert module.ANSWER_SHAPE_GUIDANCE in context
    assert "primera frase" in context


def test_join_drops_a_repeated_fragment():
    assert _join_continuation("Camping \"Casas", "Casas Viejas") == "Camping \"Casas Viejas"
    assert _join_continuation("Sin espacio", "natural sigue") == "Sin espacio natural sigue"
    assert _join_continuation("Cortado", "  con sangría") == "Cortado con sangría"
    assert _join_continuation("Texto", "") == "Texto"
    # An opening bracket needs no separator before the missing text.
    assert _join_continuation("90 km/h (", "unos 9 h)") == "90 km/h (unos 9 h)"
