"""Long-text analysis: request parsing, chapters, map-reduce and chat flow."""
import base64

import pytest
from fastapi.testclient import TestClient

import iachat.app as app_module
from iachat.attachments import AttachmentError, extract
from iachat.file_workspace import FileWorkspace, validate_name
from iachat.long_text_tool import (
    AnalysisError,
    CHUNK_CHARS,
    analysis_filename,
    analysis_markdown,
    analysis_request,
    analyze_text,
    inline_analysis_text,
    requested_chapter,
    split_chapters,
)
from iachat.store import ConversationStore

client = TestClient(app_module.app, base_url="https://testserver")


class AnalysisBackend:
    def __init__(self, synthesis="## Resumen general\nTexto analizado.\n\n## Ideas clave\n- Idea."):
        self.calls = []
        self.synthesis = synthesis

    def answer(self, messages, images=None):
        self.calls.append(messages)
        content = messages[-1]["content"]
        if "NOTAS:" in content:
            return self.synthesis
        return "Resumen breve del fragmento."


def test_analysis_requests_are_explicit_orders():
    assert analysis_request("Analizá este capítulo por capítulos")
    assert analysis_request("Quiero que analices el primer capítulo del libro")
    assert analysis_request("resumí este libro completo")
    assert analysis_request("hacé un análisis profundo del documento")
    assert analysis_request("capítulo por capítulo, decime qué pasa")
    assert requested_chapter("Quiero que analices el primer capítulo del libro") == 1
    assert requested_chapter("analizá el capítulo 2") == 2
    assert requested_chapter("resumí el último capítulo") == "last"
    assert requested_chapter("capítulo por capítulo") is None
    for text in (
        "¿Qué es el análisis de textos?",
        "¿Cómo analizar un capítulo?",
        "¿Cómo se resume un libro?",
        "hola mundo",
        "",
        None,
    ):
        assert analysis_request(text) is None, text


def test_inline_analysis_text_uses_long_pasted_content():
    body = ("Había una vez un texto largo. " * 80).strip()
    assert inline_analysis_text(body) == body
    prefixed = "Analizá este capítulo:\n" + body
    assert inline_analysis_text(prefixed) == body
    assert inline_analysis_text("analizá esto") is None


def test_split_chapters_detects_headings_and_ignores_prose_and_toc():
    body = "Contenido del capítulo con varias frases. " * 10
    text = (
        "Prólogo largo del libro. " * 20 + "\n\n"
        "Capítulo 1\n" + body + "\n\n"
        "CAPÍTULO 2 — El regreso\n" + body + "\n\n"
        "Capítulo 3 fue lo que pasó, y después nada.\n" + body + "\n\n"
        "# Capítulo final\n" + body
    )
    sections, has_chapters = split_chapters(text)
    assert has_chapters is True
    assert [s.title for s in sections] == [
        "Introducción", "Capítulo 1", "CAPÍTULO 2 — El regreso", "Capítulo final",
    ]
    assert "Prólogo largo" in sections[0].text
    assert body.strip() in sections[1].text

    toc = (
        "Capítulo 1. Inicio .... 5\nCapítulo 2. Nudo .... 12\nCapítulo 3. Fin .... 30\n"
    )
    plain = "Un texto sin encabezados. " * 30
    sections, has_chapters = split_chapters(plain)
    assert has_chapters is False and sections[0].title == "Texto completo"
    sections, has_chapters = split_chapters(toc + plain)
    # Contents entries are too short to be real chapters; the prose survives.
    assert any("Un texto sin encabezados" in s.text for s in sections)
    assert all(len(s.text) > 100 for s in sections)


def test_analyze_text_maps_each_chapter_and_synthesizes():
    backend = AnalysisBackend()
    body = "Contenido narrativo del capítulo. " * 15
    text = "".join(
        "Capítulo " + str(number) + "\n" + body + "\n\n" for number in (1, 2, 3)
    )
    result = analyze_text(backend, "libro.pdf", text, focus="analizá este libro")
    assert result["chapters"] == 3 and result["partial"] is False
    assert result["chunks_used"] == 3  # three chapters; synthesis is extra
    assert len(backend.calls) == 4
    assert [s["title"] for s in result["sections"]] == [
        "Capítulo 1", "Capítulo 2", "Capítulo 3",
    ]
    assert result["sections"][0]["notes"] == ["Resumen breve del fragmento."]
    assert all(len(call) == 1 and call[0]["role"] == "user" for call in backend.calls)
    assert "FRAGMENTO:" in backend.calls[0][0]["content"]
    assert "analizá este libro" in backend.calls[0][0]["content"]
    assert "NOTAS:" in backend.calls[-1][0]["content"]
    assert "Capítulo 3" in backend.calls[-1][0]["content"]
    report = analysis_markdown(result)
    assert report.startswith("# Análisis de «libro.pdf»")
    assert "## Resumen general" in report
    assert "1. **Capítulo 1**: Resumen breve del fragmento." in report
    assert "3. **Capítulo 3**: Resumen breve del fragmento." in report
    assert result["synthesis"].startswith("## Resumen general")


def test_analyze_text_bounds_chunks_and_reports_partial_coverage():
    backend = AnalysisBackend()
    text = ("Frase larga para rellenar el texto sin encabezados. " * 90 + "\n\n") * 24
    assert len(text) > CHUNK_CHARS * 3
    result = analyze_text(backend, "nota.txt", text, max_chunks=2)
    assert result["chunks_used"] == 2  # two fragments; synthesis is extra
    assert len(backend.calls) == 3
    assert result["partial"] is True
    assert result["analyzed_chars"] <= CHUNK_CHARS * 2
    assert result["has_chapters"] is False
    assert "Mandame la continuación" in analysis_markdown(result)
    assert "**Parte 1**" in analysis_markdown(result)


def test_analyze_text_focuses_requested_chapter_only():
    backend = AnalysisBackend()
    body = "Contenido narrativo del capítulo. " * 15
    text = "".join(
        "Capítulo " + str(number) + "\n" + body + "\n\n" for number in (1, 2, 3)
    )
    result = analyze_text(
        backend, "libro.pdf", text,
        focus="Quiero que analices el primer capítulo del libro",
    )
    assert [s["title"] for s in result["sections"]] == ["Capítulo 1"]
    assert result["chunks_used"] == 1 and len(backend.calls) == 2
    assert "Capítulo 2" not in backend.calls[0][0]["content"]
    assert "Capítulo 2" not in backend.calls[-1][0]["content"]
    assert result["partial"] is False


def test_first_chapter_prefers_numbered_title_and_skips_front_matter():
    backend = AnalysisBackend()
    blurb = "Contratapa con la sinopsis comercial del libro. " * 5
    body = "Contenido narrativo del capítulo. " * 15
    text = (
        blurb.strip() + "\n\n"
        "Capítulo 1\nINICIO UNO " + body + "\n\n"
        "Capítulo 2\nINICIO DOS " + body + "\n\n"
        "Epílogo\nCIERRE " + body
    )
    result = analyze_text(
        backend, "libro.epub", text,
        focus="Quiero que me hagas un resumen del primer capítulo. "
              "Decime situación, personajes y ambientes o lugares.",
    )
    assert [s["title"] for s in result["sections"]] == ["Capítulo 1"]
    first_prompt = backend.calls[0][0]["content"]
    assert "INICIO UNO" in first_prompt
    assert "sinopsis comercial" not in first_prompt
    assert "INICIO DOS" not in first_prompt and "CIERRE" not in first_prompt
    synthesis_prompt = backend.calls[-1][0]["content"]
    assert "responda al pedido del usuario" in synthesis_prompt
    assert "resumen del primer capítulo" in synthesis_prompt


def test_chapter_selection_takes_titles_and_last_numbered_chapter():
    body = "Contenido narrativo del capítulo. " * 15
    variants = (
        ("## Capítulo II\nMARCA II " + body + "\n\n## Capítulo III\nMARCA III " + body,
         "analizá el capítulo 2", "Capítulo II"),
        ("## 3. El final\nMARCA TRES " + body + "\n\n## 4. Otra\nMARCA CUATRO " + body,
         "resumí el capítulo tres", "3. El final"),
        ("## Capítulo 1\nMARCA A " + body + "\n\n## Capítulo 2\nMARCA B " + body
         + "\n\n## Epílogo\nMARCA C " + body,
         "resumí el último capítulo", "Capítulo 2"),
    )
    for text, focus, expected in variants:
        backend = AnalysisBackend()
        result = analyze_text(backend, "libro.epub", text, focus=focus)
        assert [s["title"] for s in result["sections"]] == [expected], focus


def test_analyze_text_provider_failures_and_empty_input():
    class Broken:
        def answer(self, messages, images=None):
            raise RuntimeError("router_down")

    with pytest.raises(AnalysisError):
        analyze_text(Broken(), "libro.txt", "Capítulo 1\n" + "texto " * 100)
    with pytest.raises(AnalysisError):
        analyze_text(AnalysisBackend(), "vacio.txt", "   ")
    with pytest.raises(AnalysisError):
        analyze_text(AnalysisBackend(""), "libro.txt", "Capítulo 1\n" + "texto " * 100)


def test_analysis_filename_is_safe():
    name = analysis_filename("Mi libro de prueba.pdf")
    assert name == "analisis-Mi libro de prueba.md"
    assert validate_name(name)
    long_name = analysis_filename("x" * 180 + ".pdf")
    assert validate_name(long_name) and len(long_name) <= 80


def test_long_extraction_limits_are_opt_in():
    big = "a" * 8_000_001
    attachment = type("A", (), {
        "name": "libro.txt", "content_base64": base64.b64encode(big.encode()).decode(),
    })()
    with pytest.raises(AttachmentError):
        extract([attachment])
    medium = "a" * 4_000_000
    attachment = type("A", (), {
        "name": "libro.txt", "content_base64": base64.b64encode(medium.encode()).decode(),
    })()
    text, _ = extract([attachment], max_chars=240_000)
    assert "aaaa" in text
    assert len(text) < 240_100
    with pytest.raises(AttachmentError):
        extract([attachment], max_file_bytes=2_000_000)


def _chat_setup(monkeypatch, tmp_path, backend):
    db = str(tmp_path / "analysis.db")
    monkeypatch.setattr(app_module, "store", ConversationStore(db))
    workspace = FileWorkspace(db)
    monkeypatch.setattr(app_module, "file_workspace", workspace)
    monkeypatch.setattr(app_module, "_signed_user", lambda cookie: "admin")
    monkeypatch.setattr(app_module, "get_backend", lambda: backend)
    return workspace


def test_chat_analyzes_long_attached_book_beyond_chat_limit(monkeypatch, tmp_path):
    backend = AnalysisBackend()
    workspace = _chat_setup(monkeypatch, tmp_path, backend)
    body = ("Texto narrativo con detalles del capítulo. " * 160).strip() + "\n\n"
    book = "".join(
        "Capítulo " + str(number) + "\n" + body for number in (1, 2, 3)
    )
    assert len(book) > 18_000
    response = client.post("/api/chat", json={
        "text": "Analizá este libro por capítulos",
        "attachments": [{
            "name": "mi libro.txt",
            "content_base64": base64.b64encode(book.encode()).decode(),
        }],
    })
    assert response.status_code == 200, response.text
    body_json = response.json()
    answer = body_json["answer"]
    assert "Análisis de «mi libro.txt»" in answer
    assert "Capítulo 1" in answer and "Capítulo 3" in answer
    assert "Descargar análisis" in answer and "/api/files/" in answer
    # The third chapter reached the model: the whole book was extracted.
    assert any("Capítulo 3" in call[0]["content"] for call in backend.calls)
    assert workspace.list("admin")[0]["name"] == "analisis-mi libro.md"
    download = client.get(
        "/api/files/" + workspace.list("admin")[0]["id"] + "/download"
    )
    assert download.status_code == 200
    assert "Descargar análisis" not in download.text
    assert "3. **Capítulo 3**" in download.text


def test_upload_without_text_inherits_previous_analysis_request(monkeypatch, tmp_path):
    backend = AnalysisBackend()
    workspace = _chat_setup(monkeypatch, tmp_path, backend)
    store = app_module.store
    store.put("cid-analisis", [
        {"role": "user", "content": "Quiero que analices el primer capítulo del libro"},
        {"role": "assistant", "content": "Pasame el texto y lo analizo."},
    ], "admin", "")
    body = ("Texto narrativo con un detalle distintivo del capítulo. " * 120).strip() + "\n\n"
    book = "".join(
        "Capítulo " + str(number) + "\nMARCADOR " + str(number) + " " + body
        for number in (1, 2, 3)
    )
    assert len(book) > 18_000
    response = client.post("/api/chat", json={
        "conversation_id": "cid-analisis",
        "text": "",
        "attachments": [{
            "name": "libro.txt",
            "content_base64": base64.b64encode(book.encode()).decode(),
        }],
    })
    assert response.status_code == 200, response.text
    answer = response.json()["answer"]
    assert "Análisis de «libro.txt»" in answer
    assert "Capítulo 1" in answer and "Capítulo 3" not in answer
    assert workspace.list("admin")[0]["name"] == "analisis-libro.md"
    # The follow-up question keeps the book text and the no-invention rule.
    followup = client.post("/api/chat", json={
        "conversation_id": "cid-analisis",
        "text": "Detallalo un poco más. Personajes, relatos, algún diálogo.",
    })
    assert followup.status_code == 200, followup.text
    last_call = backend.calls[-1]
    assert all(set(message) == {"role", "content"} for message in last_call)
    assert any("No inventes citas" in message["content"] for message in last_call)
    assert "MARCADOR 1" in last_call[-1]["content"]
    assert "Contenido de archivos adjuntos" in last_call[-1]["content"]


def test_new_analysis_order_reuses_stored_book_and_picks_numbered_chapter(monkeypatch, tmp_path):
    backend = AnalysisBackend()
    _chat_setup(monkeypatch, tmp_path, backend)
    blurb = "Contratapa con la sinopsis comercial del libro. " * 10
    body = (
        "Texto narrativo con un detalle distintivo del capítulo. " * 400
    ).strip() + "\n\n"
    book = (
        blurb.strip() + "\n\nCapítulo 1\nMARCADOR UNO " + body
        + "Capítulo 2\nMARCADOR DOS " + body
    )
    first = client.post("/api/chat", json={
        "text": "Quiero que analices el primer capítulo del libro",
        "attachments": [{
            "name": "libro.txt",
            "content_base64": base64.b64encode(book.encode()).decode(),
        }],
    })
    assert first.status_code == 200, first.text
    cid = first.json()["conversation_id"]
    calls_before = len(backend.calls)
    retry = client.post("/api/chat", json={
        "conversation_id": cid,
        "text": "Resumime bien el primer capítulo: situación, personajes y ambientes.",
    })
    assert retry.status_code == 200, retry.text
    answer = retry.json()["answer"]
    assert "Análisis de «libro.txt»" in answer
    assert len(backend.calls) > calls_before
    first_prompt = backend.calls[calls_before][0]["content"]
    assert "MARCADOR UNO" in first_prompt
    assert "sinopsis comercial" not in first_prompt
    assert "MARCADOR DOS" not in first_prompt


def test_stored_document_cut_at_limit_still_reads_its_text():
    from iachat.translate_tool import sources_from_documents

    stored = "[DOCUMENTO: grande.epub]\n" + "Texto del libro. " * 30_000
    stored = stored[:240_000]
    assert "[/DOCUMENTO]" not in stored
    items = sources_from_documents(stored)
    assert items and items[0][0] == "grande.epub"
    assert items[0][1].startswith("Texto del libro.")


def test_conversation_document_context_is_bounded_and_deleted(monkeypatch, tmp_path):
    store = ConversationStore(str(tmp_path / "docs.db"))
    store.put("c-doc", [{"role": "user", "content": "hola"}], "alice", "")
    store.save_document_context("c-doc", "alice", "Texto del libro. " * 30_000)
    saved = store.document_context("c-doc", "alice")
    assert saved.startswith("Texto del libro.") and len(saved) == 240_000
    assert store.document_context("c-doc", "other") == ""
    assert store.delete("c-doc", "alice") is True
    assert store.document_context("c-doc", "alice") == ""


def test_chat_analyzes_long_pasted_text_without_attachment(monkeypatch, tmp_path):
    backend = AnalysisBackend()
    workspace = _chat_setup(monkeypatch, tmp_path, backend)
    pasted = ("Párrafo largo pegado en el chat con información. " * 40).strip()
    response = client.post("/api/chat", json={
        "text": "Analizá este capítulo:\n" + pasted,
    })
    assert response.status_code == 200, response.text
    answer = response.json()["answer"]
    assert "Análisis de «texto pegado»" in answer
    assert "Descargar análisis" in answer
    assert workspace.list("admin")[0]["name"] == "analisis-texto pegado.md"


def test_chat_reports_analysis_failure_honestly(monkeypatch, tmp_path):
    _chat_setup(monkeypatch, tmp_path, backend=None)

    class Broken:
        def answer(self, messages, images=None):
            raise RuntimeError("router_down")

    monkeypatch.setattr(app_module, "get_backend", lambda: Broken())
    response = client.post("/api/chat", json={
        "text": "Analizá este capítulo",
        "attachments": [{
            "name": "capitulo.txt",
            "content_base64": base64.b64encode(
                ("Capítulo 1\n" + "texto " * 100).encode()
            ).decode(),
        }],
    })
    assert response.status_code == 200, response.text
    assert "No pude completar el análisis ahora" in response.json()["answer"]
