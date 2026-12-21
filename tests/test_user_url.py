"""Reading a URL the user pasted directly, and planning that read."""
import json

from iachat import web_research as research
from iachat.web_page_reader import ReadPage
from iachat.web_planner import plan_web_lookup


def test_planner_reads_a_pasted_url_even_with_summary_verb():
    plan = plan_web_lookup("Resumime esta nota: https://example.com/nota")
    assert plan.action == "search"
    assert plan.reason == "user_url"


def test_direct_url_reads_page_without_search(monkeypatch):
    seen = []

    def fake_read(urls, **kwargs):
        seen.append((list(urls), kwargs))
        return (ReadPage("https://example.com/nota", "Texto completo de la nota. " * 400),)

    def no_search(*args, **kwargs):
        raise AssertionError("no debe buscar en internet")

    monkeypatch.setattr(research, "read_pages", fake_read)
    monkeypatch.setattr(research, "search_web", no_search)
    text = research.web_evidence_with_pages("Resumime https://example.com/nota.")
    records = json.loads(text[text.index("["):text.index("]\n") + 1] if "]\n" in text else text[text.index("["):])
    assert seen[0][0] == ["https://example.com/nota"]
    assert records[0]["url"] == "https://example.com/nota"
    assert len(records[0]["page_excerpt_unverified"]) == research.DIRECT_URL_MAX_CHARS
    assert research.extracted_source_links(text)[0]["url"] == "https://example.com/nota"


def test_direct_url_failure_does_not_search_or_invent(monkeypatch):
    monkeypatch.setattr(research, "read_pages", lambda urls, **kwargs: ())
    monkeypatch.setattr(research, "search_web", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no search")))
    text = research.web_evidence_with_pages("Qué dice https://example.com/privada")
    assert "no se pudo leer" in text
    assert "no inventes" in text


def test_http_url_is_not_fetched(monkeypatch):
    monkeypatch.setattr(research, "read_pages", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no fetch")))
    text = research.web_evidence_with_pages("Mirá http://example.com/nota")
    assert "no se pudo leer" in text


def test_planner_url_beats_self_contained_verb():
    plan = plan_web_lookup("Resumí esta nota: https://example.com/nota")
    assert plan.action == "search" and plan.reason == "user_url"
    assert plan.query == "https://example.com/nota"
