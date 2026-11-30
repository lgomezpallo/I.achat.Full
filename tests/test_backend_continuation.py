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
    answer = RouterFirstBackend("https://router.example", token="t").answer(
        [{"role": "user", "content": "¿Cuánto tarda el viaje?"}]
    )
    return answer, calls


def test_answer_that_stops_mid_bold_is_completed(monkeypatch):
    texts = ['**Ituzaingó → Camping "Casas', "Casas Viejas (El Nono). ≈ 9 h de viaje."]
    answer, calls = run(monkeypatch, texts)
    assert answer == '**Ituzaingó → Camping "Casas Viejas (El Nono). ≈ 9 h de viaje.'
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


def test_join_drops_a_repeated_fragment():
    assert _join_continuation("Camping \"Casas", "Casas Viejas") == "Camping \"Casas Viejas"
    assert _join_continuation("Sin espacio", "natural sigue") == "Sin espacio natural sigue"
    assert _join_continuation("Cortado", "  con sangría") == "Cortado con sangría"
    assert _join_continuation("Texto", "") == "Texto"
