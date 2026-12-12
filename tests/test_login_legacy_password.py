from fastapi.testclient import TestClient

import iachat.app as module
from iachat.app import app
from iachat.store import ConversationStore

client = TestClient(app, base_url="https://testserver")


def _fresh_store(monkeypatch):
    monkeypatch.setattr(module, "store", ConversationStore(":memory:"))


def test_legacy_login_rejects_non_ascii_password_without_error(monkeypatch):
    _fresh_store(monkeypatch)
    monkeypatch.setenv("IACHAT_PASSWORD", "ClaveLegacy123")
    monkeypatch.setenv("IACHAT_AUTH_SECRET", "secreto-de-prueba")
    response = client.post("/auth/login", json={"username": "admin", "password": "contraseñañ"})
    assert response.status_code == 401
    assert response.json()["detail"] == "invalid_credentials"
    # A rejected password must not bootstrap the admin account.
    assert module.store.get_user("admin") is None


def test_login_without_auth_secret_does_not_create_admin(monkeypatch):
    _fresh_store(monkeypatch)
    monkeypatch.setenv("IACHAT_PASSWORD", "ClaveLegacy123")
    monkeypatch.delenv("IACHAT_AUTH_SECRET", raising=False)
    response = client.post("/auth/login", json={"username": "admin", "password": "ClaveLegacy123"})
    assert response.status_code == 503
    assert response.json()["detail"] == "auth_not_configured"
    assert module.store.get_user("admin") is None


def test_legacy_login_bootstraps_admin_and_keeps_password(monkeypatch):
    _fresh_store(monkeypatch)
    monkeypatch.setenv("IACHAT_PASSWORD", "ClaveLegacy123")
    monkeypatch.setenv("IACHAT_AUTH_SECRET", "x" * 40)
    first = client.post("/auth/login", json={"username": "admin", "password": "ClaveLegacy123"})
    assert first.status_code == 200
    assert first.json() == {"ok": True, "username": "admin"}
    assert "iachat_session=" in first.headers["set-cookie"]
    assert "Secure" in first.headers["set-cookie"]
    account = module.store.get_user("admin")
    assert account is not None and account["admin"] is True and account["enabled"] is True
    # Once created, the stored password rules: changing IACHAT_PASSWORD does not
    # invalidate the account nor allow the old environment value.
    monkeypatch.setenv("IACHAT_PASSWORD", "OtraClaveDistinta")
    assert client.post("/auth/login", json={"username": "admin", "password": "ClaveLegacy123"}).status_code == 200
    assert client.post("/auth/login", json={"username": "admin", "password": "OtraClaveDistinta"}).status_code == 401
