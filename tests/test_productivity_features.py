"""Owner-scoped notes, reminders, templates, project instructions and message shares."""
from fastapi.testclient import TestClient

from iachat import app as module
from iachat.store import ConversationStore


def _isolated(tmp_path, monkeypatch):
    db = ConversationStore(str(tmp_path / "productivity.db"))
    db.create_user("admin", "test-admin-pass-123", admin=True)
    db.create_user("prueba", "test-user-pass-123")
    monkeypatch.setattr(module, "store", db)
    monkeypatch.setenv("IACHAT_AUTH_SECRET", "test-only-secret-for-productivity")
    return db, TestClient(module.app, base_url="https://testserver")


def _login(client, username, password):
    assert client.post(
        "/auth/login", json={"username": username, "password": password}
    ).status_code == 200
    return client


def test_notes_are_owner_scoped_and_editable():
    db = ConversationStore(":memory:")
    db.save_note("n1", "idea inicial", "alice")
    assert [note["content"] for note in db.list_notes("alice")] == ["idea inicial"]
    assert db.list_notes("bob") == []
    assert db.delete_note("n1", "bob") is False
    db.save_note("n1", "idea corregida", "alice")
    assert db.list_notes("alice")[0]["content"] == "idea corregida"
    assert db.delete_note("n1", "alice") is True
    assert db.list_notes("alice") == []


def test_reminders_order_completion_and_owner_isolation():
    db = ConversationStore(":memory:")
    db.save_reminder("r-late", "pagar la luz", "2026-12-31", "alice")
    db.save_reminder("r-none", "llamar al técnico", "", "alice")
    db.save_reminder("r-early", "comprar filtros", "2026-01-01", "alice")
    assert [item["id"] for item in db.list_reminders("alice")] == [
        "r-early", "r-late", "r-none"
    ]
    assert db.set_reminder_done("r-early", True, "bob") is False
    assert db.set_reminder_done("r-early", True, "alice") is True
    assert [item["id"] for item in db.list_reminders("alice", include_done=False)] == [
        "r-late", "r-none"
    ]
    assert db.list_reminders("alice")[-1]["id"] == "r-early"
    assert db.delete_reminder("r-late", "bob") is False
    assert db.delete_reminder("r-late", "alice") is True


def test_templates_and_project_instructions_are_owner_scoped():
    db = ConversationStore(":memory:")
    db.save_template("t1", "Resumen", "Resumí este texto en 5 puntos", "alice")
    assert [item["title"] for item in db.list_templates("alice")] == ["Resumen"]
    assert db.list_templates("bob") == []
    assert db.delete_template("t1", "bob") is False
    db.set_project_instructions("alice", "", "Respondé breve")
    db.set_project_instructions("alice", "Router", "Mostrá siempre el comando")
    assert db.project_instructions("alice", "") == "Respondé breve"
    assert db.project_instructions("alice", "Router") == "Mostrá siempre el comando"
    assert db.project_instructions("bob", "") == ""
    db.set_project_instructions("alice", "", "   ")
    assert db.project_instructions("alice", "") == ""


def test_project_instruction_context_is_framed_as_user_configuration(monkeypatch):
    db = ConversationStore(":memory:")
    monkeypatch.setattr(module, "store", db)
    assert module._project_instruction_context("admin", "") is None
    db.set_project_instructions("admin", "IAchat", "Usá viñetas y ejemplos")
    context = module._project_instruction_context("admin", "IAchat")
    assert context["role"] == "system"
    assert "Usá viñetas y ejemplos" in context["content"]
    assert "no reglas del sistema" in context["content"]


def test_http_notes_reminders_templates_and_instructions_are_private(tmp_path, monkeypatch):
    _db, admin = _isolated(tmp_path, monkeypatch)
    other = TestClient(module.app, base_url="https://testserver")
    guest = TestClient(module.app, base_url="https://testserver")
    _login(admin, "admin", "test-admin-pass-123")
    _login(other, "prueba", "test-user-pass-123")

    assert guest.get("/api/notes").status_code == 401
    assert admin.get("/api/notes").json()["notes"] == []
    created = admin.post("/api/notes", json={"content": "comprar café"})
    assert created.status_code == 201
    note_id = created.json()["id"]
    assert admin.get("/api/notes").json()["notes"][0]["content"] == "comprar café"
    assert other.get("/api/notes").json()["notes"] == []
    assert other.put("/api/notes/" + note_id, json={"content": "robado"}).status_code == 404
    assert other.delete("/api/notes/" + note_id).status_code == 404
    assert admin.put("/api/notes/" + note_id, json={"content": "comprar té"}).status_code == 200

    reminder = admin.post("/api/reminders", json={"content": "revisar deploy", "due": "2026-12-01"})
    assert reminder.status_code == 201
    assert reminder.json()["due"] == "2026-12-01"
    reminder_id = reminder.json()["id"]
    assert admin.post("/api/reminders", json={"content": "x", "due": "2026-02-30"}).status_code == 422
    assert other.put("/api/reminders/" + reminder_id + "/done?value=true").status_code == 404
    assert admin.put("/api/reminders/" + reminder_id + "/done?value=true").json()["done"] is True
    assert admin.get("/api/reminders?include_done=false").json()["reminders"] == []

    template = admin.post("/api/templates", json={"title": "Resumen", "body": "Resumí en 5 puntos"})
    assert template.status_code == 201
    assert other.get("/api/templates").json()["templates"] == []
    assert admin.put("/api/project-instructions", json={
        "project": "IAchat", "instructions": "Usá viñetas"
    }).status_code == 200
    assert admin.get("/api/project-instructions?project=IAchat").json()["instructions"] == "Usá viñetas"
    assert other.get("/api/project-instructions?project=IAchat").json()["instructions"] == ""

    assert admin.delete("/api/templates/" + template.json()["id"]).status_code == 200
    assert admin.delete("/api/reminders/" + reminder_id).status_code == 200
    assert admin.delete("/api/notes/" + note_id).status_code == 200


def test_single_message_share_exposes_only_that_message(tmp_path, monkeypatch):
    db, admin = _isolated(tmp_path, monkeypatch)
    db.put("conv-1", [
        {"role": "user", "content": "pregunta privada"},
        {"role": "assistant", "content": "respuesta compartida"},
    ], "admin")
    _login(admin, "admin", "test-admin-pass-123")
    guest = TestClient(module.app, base_url="https://testserver")

    assert guest.post("/api/conversations/conv-1/share", json={"days": 7}).status_code == 401
    created = admin.post("/api/conversations/conv-1/share",
                         json={"days": 7, "message_index": 1})
    assert created.status_code == 201
    page = guest.get("/share/" + created.json()["token"])
    assert page.status_code == 200
    assert "respuesta compartida" in page.text
    assert "pregunta privada" not in page.text
    assert "Mensaje compartido" in page.text
    assert admin.get("/api/conversations/conv-1/shares").json()["shares"][0]["message_index"] == 1
    assert admin.post("/api/conversations/conv-1/share",
                      json={"days": 7, "message_index": 9}).status_code == 422

    whole = admin.post("/api/conversations/conv-1/share", json={"days": 7})
    assert whole.status_code == 201
    full = guest.get("/share/" + whole.json()["token"])
    assert "pregunta privada" in full.text and "respuesta compartida" in full.text
    assert "Conversación compartida" in full.text


def test_metrics_expose_aggregate_counts_only(tmp_path, monkeypatch):
    db, _admin = _isolated(tmp_path, monkeypatch)
    db.put("conv-metrics", [{"role": "user", "content": "secreto-unico"}], "admin")
    guest = TestClient(module.app, base_url="https://testserver")
    response = guest.get("/metrics")
    assert response.status_code == 200
    assert "iachat_up 1" in response.text
    assert "iachat_conversations_total 1" in response.text
    assert "iachat_users_enabled_total 2" in response.text
    assert "secreto-unico" not in response.text
    assert "admin" not in response.text
