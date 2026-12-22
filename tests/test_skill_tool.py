"""Reusable skills: storage, matching, Excel plan and chat integration."""
import base64
import io
import json

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from PIL import Image

import iachat.app as app_module
import iachat.ocr_tool as ocr_module
from iachat.file_workspace import FileWorkspace
from iachat.skill_tool import (
    SkillError, SkillStore, plan_catalog, run_skill, skill_answer,
    skill_failure_answer,
)
from iachat.store import ConversationStore

client = TestClient(app_module.app, base_url="https://testserver")


def _png(width=120, height=80):
    out = io.BytesIO()
    Image.new("RGB", (width, height), (240, 240, 240)).save(out, format="PNG")
    return out.getvalue()


class ExtractBackend:
    def __init__(self, output):
        self.output = output
        self.calls = []

    def answer(self, messages, images=None):
        self.calls.append((messages, images))
        if isinstance(self.output, str):
            return self.output
        return json.dumps(self.output, ensure_ascii=False)


INVOICE_PAYLOAD = {
    "filename": "factura acme.xlsx",
    "meta": [["Proveedor", "Acme"], ["Total", "2500"]],
    "columns": ["Producto", "Cantidad", "Precio"],
    "rows": [["Tornillos", 10, 150], ["Tuercas", 4, 250]],
}


def test_skill_store_seeds_defaults_once_and_matches_phrases(tmp_path):
    store = SkillStore(str(tmp_path / "skills.db"))
    skills = store.list("ana")
    assert [skill["name"] for skill in skills] == [
        "Documento o foto a Excel", "Documento o foto a PDF", "Documento o foto a Word",
    ]
    assert skills[0]["builtin"] is True and skills[0]["enabled"] is True
    assert len(store.list("ana")) == 3  # seeding is idempotent

    matched = store.match("ana", "Pasá esta factura a Excel, por favor")
    assert matched and matched["plan"] == "extract_to_xlsx"
    assert store.match("ana", "¿Cómo paso esta foto a Excel?") is not None
    assert store.match("ana", "¿Cómo sumo en Excel?") is None
    assert store.match("ana", "resumí este documento") is None
    assert store.match("ana", "") is None

    custom = store.add(
        "ana", "Presupuesto", "extract_to_xlsx",
        ["armame el presupuesto mensual", "Armame el presupuesto mensual"], "Prueba",
    )
    assert custom["triggers"] == ["armame el presupuesto mensual"]
    assert custom["builtin"] is False
    assert store.match("ana", "Armame el presupuesto mensual")["name"] == "Presupuesto"
    # Another owner does not see or modify the custom skill.
    assert store.match("beto", "Armame el presupuesto mensual") is None
    assert store.update("beto", custom["id"], enabled=False) is None
    assert store.delete("beto", custom["id"]) is False

    disabled = store.update("ana", custom["id"], enabled=False)
    assert disabled["enabled"] is False
    assert store.match("ana", "Armame el presupuesto mensual") is None
    assert store.delete("ana", custom["id"]) is True
    assert store.delete("ana", custom["id"]) is False
    assert [s["name"] for s in store.list("ana")] == [
        "Documento o foto a Excel", "Documento o foto a PDF", "Documento o foto a Word",
    ]


def test_skill_store_rejects_invalid_input(tmp_path):
    store = SkillStore(str(tmp_path / "skills.db"))
    with pytest.raises(SkillError):
        store.add("ana", "Mala", "plan_inexistente", ["a excel"])
    with pytest.raises(SkillError):
        store.add("ana", "Sin frases", "extract_to_xlsx", ["", " "])
    with pytest.raises(SkillError):
        store.add("ana", "   ", "extract_to_xlsx", ["a excel"])
    with pytest.raises(SkillError):
        store.add("ana", "Muchas", "extract_to_xlsx", [f"frase {i}" for i in range(20)])
    assert plan_catalog()[0]["id"] == "extract_to_xlsx"


def test_extract_plan_builds_csv_for_excel(tmp_path):
    workspace = FileWorkspace(str(tmp_path / "ws.db"))
    backend = ExtractBackend(INVOICE_PAYLOAD)
    context = "[DOCUMENTO: ventas.csv]\nproducto,precio\nA,10\nB,20\n[/DOCUMENTO]"
    result = run_skill(
        {"plan": "extract_to_xlsx"}, "ana", "pasá esto a excel",
        context, [], backend, workspace,
    )
    assert result["name"] == "factura acme.xlsx"
    assert result["rows"] == [["Tornillos", "10", "150"], ["Tuercas", "4", "250"]]
    assert result["meta"] == [["Proveedor", "Acme"], ["Total", "2500"]]
    assert result["ocr"] is False and result["failed"] == []
    saved = workspace.get("ana", result["file_id"])
    assert saved["name"] == "factura acme.xlsx"
    assert saved["content"].splitlines()[0] == "Producto,Cantidad,Precio"
    assert "Tornillos,10,150" in saved["content"]
    # The model receives the source data and the strict JSON instruction in
    # the user turn (Router ignores system+user for tool prompts).
    messages, _ = backend.calls[0]
    assert len(messages) == 1 and messages[0]["role"] == "user"
    assert "producto,precio" in messages[0]["content"]
    shown = skill_answer(result)
    assert "Armé **factura acme.xlsx** con 2 filas y 3 columnas." in shown
    assert "/api/files/" + result["file_id"] + "/download" in shown
    assert "| Producto | Cantidad | Precio |" in shown


def test_extract_plan_rejects_bad_model_output_and_missing_sources(tmp_path):
    workspace = FileWorkspace(str(tmp_path / "ws.db"))
    context = "[DOCUMENTO: notas.txt]\nhola\n[/DOCUMENTO]"
    with pytest.raises(SkillError) as exc:
        run_skill({"plan": "extract_to_xlsx"}, "ana", "a excel", "", [], ExtractBackend("{}"), workspace)
    assert str(exc.value) == "no_source"
    for bad in ("no es json", "{}", '{"columns":[],"rows":[]}',
                '{"columns":["A"],"rows":[]}'):
        with pytest.raises(SkillError) as exc:
            run_skill({"plan": "extract_to_xlsx"}, "ana", "a excel", context, [],
                      ExtractBackend(bad), workspace)
        assert str(exc.value) == "extract_failed"
    assert "No pude extraer datos ordenados" in skill_failure_answer(SkillError("extract_failed"))
    assert "No encontré datos legibles" in skill_failure_answer("no_source")
    assert "No pude consultar al modelo" in skill_failure_answer("model_unavailable")


def test_extract_plan_handles_fences_meta_dict_and_row_limit(tmp_path):
    workspace = FileWorkspace(str(tmp_path / "ws.db"))
    payload = {
        "filename": "../../mal nombre?.xlsx",
        "meta": {"Proveedor": "Acme"},
        "columns": ["A", "B"],
        "rows": [{"A": "fila", "B": 1}] + [["x", "y"]] * 450,
    }
    backend = ExtractBackend("```json\n" + json.dumps(payload) + "\n```")
    context = "[DOCUMENTO: datos.txt]\ntexto\n[/DOCUMENTO]"
    result = run_skill(
        {"plan": "extract_to_xlsx"}, "ana", "a excel", context, [], backend, workspace,
    )
    assert result["name"] == "mal nombre.xlsx"
    assert len(result["rows"]) == 400 and result["truncated"] is True
    assert result["meta"] == [["Proveedor", "Acme"]]
    assert result["rows"][0] == ["fila", "1"]
    assert "incluí las primeras" in skill_answer(result)


def test_skill_endpoints_manage_owner_skills(monkeypatch, tmp_path):
    monkeypatch.setattr(app_module, "skill_store", SkillStore(str(tmp_path / "skills.db")))
    monkeypatch.setattr(app_module, "_signed_user", lambda cookie: "admin")
    listing = client.get("/api/skills")
    assert listing.status_code == 200
    body = listing.json()
    assert body["plans"][0]["id"] == "extract_to_xlsx"
    assert body["skills"][0]["name"] == "Documento o foto a Excel"

    created = client.post("/api/skills", json={
        "name": "Presupuesto a planilla",
        "plan": "extract_to_xlsx",
        "triggers": ["presupuesto a planilla"],
        "description": "Prueba",
    })
    assert created.status_code == 201, created.text
    skill = created.json()
    assert skill["triggers"] == ["presupuesto a planilla"]

    bad = client.post("/api/skills", json={
        "name": "Mala", "plan": "otro", "triggers": ["a excel"],
    })
    assert bad.status_code == 422
    empty = client.put("/api/skills/" + skill["id"], json={"triggers": []})
    assert empty.status_code == 422

    updated = client.put("/api/skills/" + skill["id"], json={
        "triggers": ["presupuesto en planilla"], "enabled": False,
    })
    assert updated.status_code == 200
    assert updated.json()["enabled"] is False
    assert updated.json()["triggers"] == ["presupuesto en planilla"]
    assert client.put("/api/skills/inexistente", json={"enabled": True}).status_code == 404

    deleted = client.delete("/api/skills/" + skill["id"])
    assert deleted.status_code == 200
    assert client.delete("/api/skills/" + skill["id"]).status_code == 404


def test_convert_plans_build_pdf_and_word_files(tmp_path):
    workspace = FileWorkspace(str(tmp_path / "ws.db"))
    context = "[DOCUMENTO: notas.txt]\nhola mundo\n[/DOCUMENTO]"
    pdf = run_skill(
        {"plan": "to_pdf"}, "ana", "pasá esto a pdf", context, [],
        ExtractBackend("no se usa"), workspace,
    )
    assert pdf["name"] == "notas.pdf" and pdf["kind"] == "pdf"
    assert pdf["sources"] == ["notas.txt"]
    saved = workspace.get("ana", pdf["file_id"])
    assert saved["name"] == "notas.pdf" and "hola mundo" in saved["content"]
    shown = skill_answer(pdf)
    assert "Armé **notas.pdf**" in shown and "Descargar PDF" in shown
    word = run_skill(
        {"plan": "to_docx"}, "ana", "pasá esto a word", context, [],
        ExtractBackend("no se usa"), workspace,
    )
    assert word["name"] == "notas.docx" and word["kind"] == "docx"
    assert "Descargar Word" in skill_answer(word)
    store = SkillStore(str(tmp_path / "skills.db"))
    assert store.match("ana", "Pasá este documento a PDF")["plan"] == "to_pdf"
    assert store.match("ana", "Convertilo a Word")["plan"] == "to_docx"
    assert store.match("ana", "¿Qué es un PDF?") is None
    assert "no está disponible" not in skill_failure_answer(
        SkillError("no_source"), "to_pdf"
    )


def test_chat_learns_a_skill_from_conversation(monkeypatch, tmp_path):
    learned = {
        "name": "Apunte a PDF", "description": "Pasa apuntes a PDF",
        "plan": "to_pdf", "triggers": ["armame el apunte"],
    }
    backend = ExtractBackend(learned)
    _chat_setup(monkeypatch, tmp_path, backend)
    response = client.post("/api/chat", json={
        "text": "Guardá una habilidad para pasar apuntes a PDF: cuando diga armame el apunte",
    })
    assert response.status_code == 200, response.text
    answer = response.json()["answer"]
    assert "Guardé la habilidad **Apunte a PDF**" in answer
    assert "armame el apunte" in answer
    matched = app_module.skill_store.match("admin", "Armame el apunte")
    assert matched and matched["plan"] == "to_pdf"
    messages, _ = backend.calls[0]
    assert len(messages) == 1 and messages[0]["role"] == "user"
    assert "extract_to_xlsx" in messages[0]["content"]
    assert "to_pdf" in messages[0]["content"]

    unknown = ExtractBackend({
        "name": "Cualquiera", "plan": "plan_inexistente", "triggers": ["hacelo"],
    })
    monkeypatch.setattr(app_module, "get_backend", lambda: unknown)
    ask = client.post("/api/chat", json={
        "text": "Creá una habilidad que haga magia",
    })
    assert ask.status_code == 200, ask.text
    body = ask.json()["answer"]
    assert "elegí uno de los planes disponibles" in body
    assert "Convertir a PDF" in body
    assert app_module.skill_store.match("admin", "hacelo") is None


def _chat_setup(monkeypatch, tmp_path, backend):
    db = str(tmp_path / "chat-skills.db")
    monkeypatch.setattr(app_module, "store", ConversationStore(db))
    monkeypatch.setattr(app_module, "file_workspace", FileWorkspace(db))
    monkeypatch.setattr(app_module, "skill_store", SkillStore(db))
    monkeypatch.setattr(app_module, "_signed_user", lambda cookie: "admin")
    monkeypatch.setattr(app_module, "get_backend", lambda: backend)


def test_chat_photo_invoice_becomes_downloadable_excel(monkeypatch, tmp_path):
    backend = ExtractBackend(INVOICE_PAYLOAD)
    _chat_setup(monkeypatch, tmp_path, backend)
    monkeypatch.setattr(
        ocr_module, "ocr_image",
        lambda raw: "FACTURA\nProveedor: Acme\nTornillos 10 x 150\nTuercas 4 x 250\nTotal: 2500",
    )
    response = client.post("/api/chat", json={
        "text": "Pasá esta factura a Excel",
        "attachments": [{
            "name": "factura.png",
            "content_base64": base64.b64encode(_png()).decode(),
        }],
    })
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["generated_file"]["name"] == "factura acme.xlsx"
    assert "/api/files/" in body["answer"]
    assert "revisá los importes" in body["answer"]
    assert len(backend.calls) == 1 and backend.calls[0][0][0]["role"] == "user"
    download = client.get("/api/files/" + body["generated_file"]["id"] + "/download")
    assert download.status_code == 200
    book = load_workbook(io.BytesIO(download.content))
    sheet = book.active
    assert sheet["A1"].value == "Producto"
    assert sheet["A2"].value == "Tornillos"
    assert sheet["B2"].value == 10
    assert sheet["C3"].value == 250


def test_chat_skill_failure_is_reported_without_inventing_data(monkeypatch, tmp_path):
    backend = ExtractBackend("esto no es json")
    _chat_setup(monkeypatch, tmp_path, backend)
    monkeypatch.setattr(ocr_module, "ocr_image", lambda raw: "texto ilegible sin tabla")
    response = client.post("/api/chat", json={
        "text": "convertí esto a excel",
        "attachments": [{
            "name": "foto.png",
            "content_base64": base64.b64encode(_png()).decode(),
        }],
    })
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["generated_file"] is None
    assert "No pude extraer datos ordenados" in body["answer"]

    monkeypatch.setattr(ocr_module, "ocr_image", lambda raw: "")
    failed_ocr = client.post("/api/chat", json={
        "text": "convertí esto a excel",
        "attachments": [{
            "name": "borrosa.png",
            "content_base64": base64.b64encode(_png()).decode(),
        }],
    })
    assert failed_ocr.status_code == 200
    assert "No encontré datos legibles" in failed_ocr.json()["answer"]


def test_disabled_skill_falls_through_to_normal_chat(monkeypatch, tmp_path):
    class NormalBackend:
        def __init__(self):
            self.calls = 0

        def answer(self, messages, images=None):
            self.calls += 1
            return "Respuesta normal."

    backend = NormalBackend()
    _chat_setup(monkeypatch, tmp_path, backend)
    monkeypatch.setattr(ocr_module, "ocr_image", lambda raw: "texto")
    monkeypatch.setattr("iachat.auto_memory.learn", lambda *args: None)
    skills = app_module.skill_store.list("admin")
    app_module.skill_store.update("admin", skills[0]["id"], enabled=False)
    response = client.post("/api/chat", json={
        "text": "Pasá esto a excel",
        "attachments": [{
            "name": "nota.png",
            "content_base64": base64.b64encode(_png()).decode(),
        }],
    })
    assert response.status_code == 200, response.text
    assert response.json()["generated_file"] is None
    assert backend.calls >= 1
