"""Conversation controls, daily quota, share links and account deletion."""
import time

import pytest
from fastapi.testclient import TestClient

import iachat.app as module
import iachat.tool_planner as tool_planner
from iachat.file_workspace import FileWorkspace
from iachat.store import ConversationStore
from iachat.structured_data import StructuredStore
from iachat.tool_planner import FileAction

client = TestClient(module.app, base_url="https://testserver")


class FakeBackend:
    def answer(self, messages):
        return "respuesta " + str(len(messages))


@pytest.fixture(autouse=True)
def controls(monkeypatch, tmp_path):
    store = ConversationStore(":memory:")
    store.create_user("admin", "test-password", admin=True)
    monkeypatch.setattr(module, "store", store)
    monkeypatch.setattr(module, "_signed_user", lambda cookie: "admin")
    monkeypatch.setattr(module, "get_backend", lambda: FakeBackend())
    monkeypatch.setattr(module, "file_workspace", FileWorkspace(str(tmp_path / "files.db")))
    monkeypatch.setattr(module, "structured_store", StructuredStore(str(tmp_path / "data.db")))
    monkeypatch.setenv("IACHAT_DAILY_TURN_LIMIT", "50")
    return store


def chat(text="Hola", **extra):
    response = client.post("/api/chat", json={"text": text, **extra})
    assert response.status_code == 200, response.text
    return response.json()


def test_rename_pin_and_archive(controls):
    conversation_id = chat()["conversation_id"]
    renamed = client.put(f"/api/conversations/{conversation_id}/title",
                         json={"title": "  Plan   semanal "})
    assert renamed.status_code == 200
    assert renamed.json()["title"] == "Plan semanal"

    assert client.put(f"/api/conversations/{conversation_id}/pinned?value=true").status_code == 200
    listing = client.get("/api/conversations").json()["conversations"]
    assert listing[0]["id"] == conversation_id
    assert listing[0]["pinned"] is True
    assert listing[0]["title"] == "Plan semanal"

    # A later turn must not overwrite a manual title.
    chat("Otro mensaje", conversation_id=conversation_id)
    listing = client.get("/api/conversations").json()["conversations"]
    assert listing[0]["title"] == "Plan semanal"

    assert client.put(f"/api/conversations/{conversation_id}/archived?value=true").status_code == 200
    assert client.get("/api/conversations").json()["conversations"] == []
    archived = client.get("/api/conversations?archived=true").json()["conversations"]
    assert [item["id"] for item in archived] == [conversation_id]
    assert archived[0]["archived"] is True


def test_search_reports_message_index(controls):
    conversation_id = chat("Primer mensaje sobre el contrato")["conversation_id"]
    chat("Segundo mensaje", conversation_id=conversation_id)
    match = client.get("/api/conversations/search?q=contrato").json()["matches"][0]
    assert match["message_index"] == 0
    assert match["hit_count"] == 1


def test_daily_limit_blocks_model_turns(controls, monkeypatch):
    monkeypatch.setenv("IACHAT_DAILY_TURN_LIMIT", "1")
    chat("primer turno")
    blocked = client.post("/api/chat", json={"text": "segundo turno"})
    assert blocked.status_code == 429
    assert blocked.json()["detail"] == "daily_limit_reached"
    assert blocked.headers["x-iachat-remaining"] == "0"

    usage = client.get("/api/usage").json()
    assert usage["used"] == 1
    assert usage["limit"] == 1
    assert usage["remaining"] == 0


def test_regenerate_and_edit_last_turn(controls):
    conversation_id = chat("Hola")["conversation_id"]

    regenerated = client.post("/api/chat", json={
        "conversation_id": conversation_id, "regenerate": True})
    assert regenerated.status_code == 200
    assert len(regenerated.json()["history"]) == 2
    assert regenerated.json()["history"][0]["content"] == "Hola"

    edited = client.post("/api/chat", json={
        "conversation_id": conversation_id, "edit_last": True, "text": "Buenas"})
    assert edited.status_code == 200
    assert len(edited.json()["history"]) == 2
    assert edited.json()["history"][0]["content"] == "Buenas"
    stored = client.get(f"/api/conversations/{conversation_id}").json()["history"]
    assert [item["role"] for item in stored] == ["user", "assistant"]
    assert stored[0]["content"] == "Buenas"


def test_export_markdown_and_pdf(controls):
    conversation_id = chat("Contenido exportable")["conversation_id"]
    markdown = client.get(f"/api/conversations/{conversation_id}/export?format=md")
    assert markdown.status_code == 200
    assert "Contenido exportable" in markdown.text
    assert "attachment" in markdown.headers["content-disposition"]
    pdf = client.get(f"/api/conversations/{conversation_id}/export?format=pdf")
    assert pdf.status_code == 200
    assert pdf.content.startswith(b"%PDF")
    assert client.get(f"/api/conversations/{conversation_id}/export?format=exe").status_code == 422


def test_share_link_is_escaped_and_revocable(controls):
    conversation_id = chat("<script>alert(1)</script>")["conversation_id"]
    created = client.post(f"/api/conversations/{conversation_id}/share", json={"days": 7})
    assert created.status_code == 201
    token = created.json()["token"]

    page = client.get("/share/" + token)
    assert page.status_code == 200
    assert "<script>alert(1)</script>" not in page.text
    assert "&lt;script&gt;" in page.text
    assert page.headers["cache-control"] == "no-store"

    shares = client.get(f"/api/conversations/{conversation_id}/shares").json()["shares"]
    assert shares[0]["token"] == token

    assert client.delete("/api/shares/" + token).status_code == 200
    assert client.get("/share/" + token).status_code == 404
    assert client.post(f"/api/conversations/{conversation_id}/share",
                       json={"days": 0}).status_code == 422


def test_expired_share_stops_working(controls):
    conversation_id = chat()["conversation_id"]
    token = client.post(f"/api/conversations/{conversation_id}/share",
                        json={"days": 1}).json()["token"]
    controls._db.execute("UPDATE conversation_shares SET expires_at=? WHERE token=?",
                         (int(time.time()) - 1, token))
    controls._db.commit()
    assert client.get("/share/" + token).status_code == 404


def test_last_admin_cannot_delete_own_account(controls):
    response = client.post("/api/account/delete",
                           json={"confirm": "admin", "password": "test-password"})
    assert response.status_code == 409
    assert controls.get_user("admin") is not None


def test_account_deletion_removes_owner_data(controls, monkeypatch):
    controls.create_user("bob", "bob-password")
    monkeypatch.setattr(module, "_signed_user", lambda cookie: "bob")
    conversation_id = chat("dato privado")["conversation_id"]
    module.file_workspace.save("bob", "nota.md", "hola")

    assert client.post("/api/account/delete", json={
        "confirm": "otro", "password": "bob-password"}).status_code == 422
    assert client.post("/api/account/delete", json={
        "confirm": "bob", "password": "mal"}).status_code == 401
    deleted = client.post("/api/account/delete", json={
        "confirm": "bob", "password": "bob-password"})
    assert deleted.status_code == 200

    assert controls.get(conversation_id, "bob") is None
    assert controls.get_user("bob") is None
    assert module.file_workspace.list("bob") == []


def test_audit_log_is_admin_only(controls, monkeypatch):
    controls.audit("bob", "login")
    events = client.get("/api/audit?limit=10").json()["events"]
    assert any(event["owner"] == "bob" and event["action"] == "login" for event in events)

    controls.create_user("bob", "bob-password")
    monkeypatch.setattr(module, "_signed_user", lambda cookie: "bob")
    assert client.get("/api/audit").status_code == 403


class FileBackend:
    def answer(self, messages):
        return '{"name": "nota.md", "content": "# Nota"}'


class SuggestionsBackend:
    def answer(self, messages):
        return '["Prefiere respuestas breves"]'


def test_file_generation_consumes_daily_turn(controls, monkeypatch):
    monkeypatch.setattr(module, "get_backend", lambda: FileBackend())
    generated = client.post("/api/files/generate", json={"instruction": "Hacé una nota"})
    assert generated.status_code == 201, generated.text
    assert client.get("/api/usage").json()["used"] == 1

    monkeypatch.setenv("IACHAT_DAILY_TURN_LIMIT", "1")
    blocked = client.post("/api/files/generate", json={"instruction": "Otra nota"})
    assert blocked.status_code == 429
    assert blocked.json()["detail"] == "daily_limit_reached"


def test_chat_that_generates_a_file_consumes_one_turn(controls, monkeypatch):
    # The plain chat path reserves the turn and the in-chat file tool must not
    # reserve it again: with a limit of 1, a double charge would reject the very
    # request that generated the file.
    monkeypatch.setenv("IACHAT_DAILY_TURN_LIMIT", "1")
    monkeypatch.setattr(module, "get_backend", lambda: FileBackend())
    monkeypatch.setattr(tool_planner, "is_file_action_candidate", lambda text: True)
    monkeypatch.setattr(tool_planner, "select_file_action",
                        lambda *args, **kwargs: FileAction("create"))

    generated = chat("Creá un informe descargable")
    assert generated["generated_file"]["name"] == "nota.md"
    assert client.get("/api/usage").json()["used"] == 1
    blocked = client.post("/api/chat", json={"text": "Otra consulta"})
    assert blocked.status_code == 429


class UnreachableBackend:
    def answer(self, messages):
        raise AssertionError("la planilla determinista no debe llamar al modelo")


def test_explicit_spreadsheet_columns_do_not_consume_a_turn(controls, monkeypatch):
    # Explicit columns fully specify the sheet, so it is built without the model
    # and must not spend a daily turn. With a limit of 1, charging it would leave
    # the account unable to hold a single conversation turn.
    monkeypatch.setenv("IACHAT_DAILY_TURN_LIMIT", "1")
    monkeypatch.setattr(module, "get_backend", lambda: UnreachableBackend())

    generated = client.post("/api/files/generate", json={
        "instruction": "Creame una planilla Excel para gastos. "
                       "Que tenga fecha, concepto, categoría e importe.",
    })
    assert generated.status_code == 201, generated.text
    assert generated.json()["name"] == "planilla.xlsx"
    assert client.get("/api/usage").json()["used"] == 0

    monkeypatch.setattr(module, "get_backend", lambda: FakeBackend())
    chat("Un turno normal")
    assert client.get("/api/usage").json()["used"] == 1


def test_memory_suggestions_consume_daily_turn(controls, monkeypatch):
    conversation_id = chat("Prefiero respuestas breves")["conversation_id"]
    monkeypatch.setattr(module, "get_backend", lambda: SuggestionsBackend())
    suggested = client.post("/api/memories/suggest",
                            json={"conversation_id": conversation_id})
    assert suggested.status_code == 200, suggested.text
    assert client.get("/api/usage").json()["used"] == 2


def test_structured_records_consume_daily_turn(controls, monkeypatch):
    monkeypatch.setattr(module, "handle_structured_chat",
                        lambda *args, **kwargs: {"answer": "registro guardado"})
    response = chat("anotá un gasto de 500 en comida")
    assert response["answer"] == "registro guardado"
    assert client.get("/api/usage").json()["used"] == 1
