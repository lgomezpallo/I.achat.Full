"""A Router that says the answer was cut must trigger a continuation.

Reading the text's shape is a guess; the stop reason is evidence.
"""
import iachat.backend as module
from iachat.backend import RouterFirstBackend, _router_reports_cut


class Reply:
    def __init__(self, text, finish_reason=None, truncated=None, ok=True, status=200):
        self.status_code = status
        self.body = {"ok": ok, "text": text}
        if finish_reason is not None:
            self.body["finish_reason"] = finish_reason
        if truncated is not None:
            self.body["truncated"] = truncated

    def json(self):
        return self.body


def answer_with(monkeypatch, replies, question="Contame el itinerario del viaje."):
    calls = []

    def fake_post(url, headers, json, timeout):
        calls.append(json)
        return replies[len(calls) - 1]

    monkeypatch.setattr(module.httpx, "post", fake_post)
    answer = RouterFirstBackend("https://router.example", token="t").answer(
        [{"role": "user", "content": question}]
    )
    return answer, calls


def test_finish_reason_length_forces_continuation(monkeypatch):
    # The text ends on a complete word, so only the stop reason reveals the cut.
    replies = [
        Reply("El viaje tarda unas 9 h", finish_reason="length"),
        Reply("con el último tramo lento.", finish_reason="stop"),
    ]
    answer, calls = answer_with(monkeypatch, replies)
    assert len(calls) == 2
    assert calls[1]["task"] == module.CONTINUATION_PROMPT
    assert answer == "El viaje tarda unas 9 h con el último tramo lento."


def test_truncated_flag_forces_continuation_even_without_finish_reason(monkeypatch):
    replies = [
        Reply("El viaje tarda unas 9 h", truncated=True),
        Reply("en total.", truncated=False),
    ]
    answer, calls = answer_with(monkeypatch, replies)
    assert len(calls) == 2
    assert answer == "El viaje tarda unas 9 h en total."


def test_complete_answer_with_stop_reason_is_sent_once(monkeypatch):
    answer, calls = answer_with(
        monkeypatch, [Reply("El viaje tarda unas 9 h.", finish_reason="stop")]
    )
    assert len(calls) == 1
    assert answer == "El viaje tarda unas 9 h."


def test_continuations_stay_capped(monkeypatch):
    replies = [
        Reply("El viaje tarda unas 9 h", finish_reason="length"),
        Reply(" y algo más", finish_reason="length"),
        Reply(" y más", finish_reason="length"),
        Reply(" sobra", finish_reason="length"),
    ]
    answer, calls = answer_with(monkeypatch, replies)
    assert len(calls) == 3
    assert answer == "El viaje tarda unas 9 h y algo más y más"


def test_signal_reading_never_invents_a_stop():
    assert _router_reports_cut({"truncated": True}) is True
    assert _router_reports_cut({"finish_reason": "length"}) is True
    assert _router_reports_cut({"finish_reason": "MAX_TOKENS"}) is True
    assert _router_reports_cut({"finish_reason": "stop"}) is False
    assert _router_reports_cut({"truncated": False}) is False
    # An older Router sends neither field: fall back to the text, not to a claim.
    assert _router_reports_cut({}) is False
