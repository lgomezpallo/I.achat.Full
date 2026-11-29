import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = json.loads((ROOT / "config" / "providers.json").read_text(encoding="utf-8"))
SCRIPT = ROOT / "scripts" / "router_providers.py"


def test_manifest_is_coherent():
    providers = MANIFEST["providers"]
    ids = [provider["id"] for provider in providers]
    assert len(ids) == len(set(ids)) == 8
    for provider in providers:
        assert provider["env_var"].isupper()
        assert provider["env_var"].endswith(("_API_KEY", "_API_TOKEN"))
        assert provider["base_url"].startswith("https://")
        assert provider["credential_storage"] in ("env", "router_db")
        assert isinstance(provider["configured"], bool)
        assert int(provider["priority"]) > 0


def _backend_providers():
    """Lee PROVIDERS del fuente, sin importar el paquete ni sus dependencias."""
    import ast

    tree = ast.parse((ROOT / "iachat" / "backend.py").read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == "ProviderBackend":
            for statement in node.body:
                targets = getattr(statement, "targets", [])
                if any(getattr(target, "id", None) == "PROVIDERS" for target in targets):
                    return ast.literal_eval(statement.value)
    raise AssertionError("ProviderBackend.PROVIDERS no encontrado")


def test_iachat_direct_matches_backend():
    direct = {name: (env_var, url) for name, env_var, url, _ in _backend_providers()}
    declared = {
        provider["id"]: (provider["env_var"], provider["base_url"])
        for provider in MANIFEST["providers"]
        if provider.get("iachat_direct")
    }
    assert declared == direct


def _inventory(tmp_path, providers):
    path = tmp_path / "inventory.json"
    path.write_text(json.dumps({"providers": providers}), encoding="utf-8")
    return path


def test_check_reports_router_drift(tmp_path):
    live = [
        {"id": provider["id"], "configured": provider["configured"]}
        for provider in MANIFEST["providers"]
        if provider["id"] != "openrouter"
    ]
    completed = subprocess.run(
        [sys.executable, str(SCRIPT), "check", "--inventory", str(_inventory(tmp_path, live))],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 1
    assert "falta en el Router: openrouter" in completed.stdout


def test_check_reports_changed_state(tmp_path):
    live = [
        {"id": provider["id"],
         "configured": True if provider["id"] == "nvidia" else provider["configured"]}
        for provider in MANIFEST["providers"]
    ]
    completed = subprocess.run(
        [sys.executable, str(SCRIPT), "check", "--inventory", str(_inventory(tmp_path, live))],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 1
    assert "estado distinto: nvidia está configurado en el Router" in completed.stdout


def test_check_accepts_matching_inventory(tmp_path):
    live = [
        {"id": provider["id"], "configured": provider["configured"]}
        for provider in MANIFEST["providers"]
    ]
    completed = subprocess.run(
        [sys.executable, str(SCRIPT), "check", "--inventory", str(_inventory(tmp_path, live))],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0
    assert completed.stdout.strip() == "PROVIDERS_DRIFT=none"
