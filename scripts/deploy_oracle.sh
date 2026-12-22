#!/usr/bin/env bash
# Runs on Oracle, receives the GitHub run ID. Requires existing ubuntu sudo permissions.
set -Eeuo pipefail
run_id="${1:?missing_run_id}"
deploy_started_epoch="$(date +%s)"
[[ "$run_id" =~ ^[0-9]+$ ]] || { echo "invalid_run_id"; exit 1; }
app="$HOME/Proyecto/Aplicaciones/IAchat"
archive="/tmp/iachat-release-${run_id}.tar.gz"
# Keep an operator-recoverable snapshot after a successful deployment.
# Do not include SQLite, .env files, or the virtualenv in the code backup.
# Every snapshot is private and tied to the immutable GitHub run ID.
umask 077
recovery_base="$HOME/.local/state/iachat-releases"
install -d -m 700 "$recovery_base"
recovery_dir="$(mktemp -d "$recovery_base/${run_id}.XXXXXX")"
stage="$recovery_dir/stage"
backup="$recovery_dir/backup"
mkdir -m 700 "$stage" "$backup"
deployed=0
# The unit pins the listen port (currently 8001); every local check must follow
# the unit instead of assuming uvicorn's default port.
app_port="$(sudo -n systemctl show iachat -p ExecStart --value 2>/dev/null |
  grep -oE -- '--port[= ][0-9]+' | grep -oE '[0-9]+' | head -1 || true)"
app_port="${app_port:-8000}"
[[ "$app_port" =~ ^[0-9]+$ ]] || { echo "::error::IAchat listen port could not be determined."; exit 1; }
base="http://127.0.0.1:$app_port"
export IACHAT_CHECK_BASE="$base"
echo "IAchat loopback check port: $app_port"
# Keep the previous systemd override for a real configuration rollback.
# The file name is historical: this drop-in now selects the Router backend.
dropin="/etc/systemd/system/iachat.service.d/20-integrated-providers.conf"
dropin_backup="$stage/.env.iachat-systemd-rollback"
dropin_existed=0
dropin_changed=0
cleanup() { rm -rf -- "$recovery_dir"; rm -f "$archive"; }
rollback() {
  status=$?
  rollback_incomplete=0
  if [[ "$status" -eq 0 ]]; then
    # The previous code and systemd drop-in must remain available for an
    # explicitly approved post-deployment rollback. Never print their contents.
    rm -f "$archive"
    echo "Recovery snapshot retained for authorized rollback: $recovery_dir"
    return 0
  fi
  if [[ "$status" -ne 0 && "$deployed" -eq 1 ]]; then
    echo "Deployment failed; reverting application code."
    # Only allowlisted status metadata from this deployment. Never emit raw
    # journal entries, prompts, response bodies or credential-bearing errors.
    sudo -n journalctl -u iachat --since "@$deploy_started_epoch" --no-pager --output=cat 2>/dev/null |
      grep -oE 'IACHAT_PROVIDER_DIAG provider=(groq|openrouter|nvidia) model=[A-Za-z0-9./:_-]+ status=[A-Za-z0-9_]+' |
      sort | uniq -c | head -40 || true
    # Only remove files introduced by this release; preserve runtime data.
    rollback_ok=1
    if ! python3 "$stage/scripts/rollback_release.py" "$stage" "$backup" "$app"; then
      rollback_ok=0
      echo "::error::New release file cleanup failed; manual inspection required."
    fi
    # --checksum avoids rsync skipping changed files with identical size/mtime.
    if ! rsync -a --checksum --exclude='.venv/' --exclude='.git/' --exclude='__pycache__/' --exclude='*.db' --exclude='*.db-*' --exclude='*.sqlite' --exclude='*.sqlite-*' --exclude='*.sqlite3' --exclude='*.sqlite3-*' --exclude='.env' --exclude='.env.*' \
      "$backup/" "$app/"; then
      rollback_ok=0
      echo "::error::Previous application files could not be fully restored."
    fi
    if ! "$app/.venv/bin/python" -m pip install -e "$app" --disable-pip-version-check -q; then
      rollback_ok=0
      echo "::error::Previous application dependencies could not be restored."
    fi
    # Restore the original backend configuration before restarting old code.
    config_restored=1
    if [[ "$dropin_changed" -eq 1 ]]; then
      if [[ "$dropin_existed" -eq 1 ]]; then
        sudo -n cp -p "$dropin_backup" "$dropin" || config_restored=0
      else
        sudo -n rm -f "$dropin" || config_restored=0
      fi
      sudo -n systemctl daemon-reload || config_restored=0
    fi
    if ! sudo -n systemctl restart iachat; then
      rollback_ok=0
      echo "::error::Previous IAchat service could not be restarted."
    fi
    # systemctl restart can return before Uvicorn binds its socket. Wait for
    # actual readiness instead of declaring rollback broken on the first curl.
    rollback_ready=0
    for attempt in $(seq 1 25); do
      if sudo -n systemctl is-active --quiet iachat && curl -fsS --max-time 3 "$base/health" >/dev/null 2>&1; then
        rollback_ready=1
        break
      fi
      sleep 1
    done
    if [[ "$rollback_ok" -eq 1 && "$config_restored" -eq 1 && "$rollback_ready" -eq 1 ]]; then
      echo "Rollback health: OK (inference not verified)"
    else
      rollback_incomplete=1
      echo "::error::Rollback health check failed after 25 attempts; manual recovery required."
    fi
  fi
  if [[ "$rollback_incomplete" -eq 1 ]]; then
    # Keep both the previous code and systemd drop-in backup for manual repair.
    # mktemp directories are private; do not print their contents or secrets.
    echo "::error::Rollback incomplete; preserving recovery files: backup=$backup stage=$stage"
  else
    cleanup
  fi
  exit "$status"
}
trap rollback EXIT
# Fail with a cause: an EXIT trap with nothing rolled back would otherwise end
# the run silently and leave no clue about which precondition was missing.
test -f "$archive" || { echo "::error::Release archive not found: $archive"; exit 1; }
test -d "$app/.venv" || { echo "::error::Virtualenv missing: $app/.venv"; exit 1; }
# rsync-based releases never create a Git checkout, and none is required: the
# code comes from the release archive and the rollback snapshot restores files.
# Keep it informational instead of a gate that can never pass on a fresh VM.
test -d "$app/.git" || echo "No Git checkout in $app; deploying the release archive only."
# Clean code replacement, explicitly approved: production edits are not a release gate.
# Back up the complete existing application code (including modified tracked
# files) BEFORE replacing it. Runtime databases, credentials and venv remain
# excluded from rsync and are never deleted by the deployment.
# The Git checkout itself is not reset, rewritten or removed.
command -v rsync >/dev/null
command -v python3 >/dev/null
tar -xzf "$archive" -C "$stage" --no-same-owner
test -f "$stage/pyproject.toml"
test -f "$stage/iachat/app.py"
# Require the existing rollback script to be present in the release.
test -f "$stage/scripts/rollback_release.py"
# Root-run helpers used to compile their own modules into $app, and umask 077
# left a root-owned 0700 __pycache__ that the deploy user cannot even open: the
# next backup copy then dies with rsync 23. Clear that residue (bytecode only,
# idempotent) and keep new helpers from writing it; a failure here only warns.
sudo -n find "$app" -type d -name __pycache__ -user root -exec rm -rf -- {} + 2>/dev/null \
  || echo "::warning::Could not clear root-owned bytecode caches under the app."
# A partial backup copy (rsync exit 23) must name its cause: the operator does
# not always have the job log. Emit allowlisted metadata only (paths and free
# space), never file contents. Nothing has been replaced at this point.
backup_log="$recovery_dir/backup-rsync.log"
if ! rsync -a --exclude='.git/' --exclude='.venv/' --exclude='__pycache__/' --exclude='*.db' --exclude='*.db-*' --exclude='*.sqlite' --exclude='*.sqlite-*' --exclude='*.sqlite3' --exclude='*.sqlite3-*' --exclude='.env' --exclude='.env.*' "$app/" "$backup/" 2>"$backup_log"; then
  echo "::error::Rollback backup copy failed (rsync); the release was not installed."
  while IFS= read -r rsync_line; do
    echo "::error::rsync reported: ${rsync_line:0:300}"
  done < <(grep -v '^[[:space:]]*$' "$backup_log" | head -5 || true)
  while IFS= read -r blocked_path; do
    echo "::error::Unreadable entry blocks the backup: $blocked_path"
  done < <(find "$app" \( -path "$app/.git" -o -path "$app/.venv" \) -prune -o -type f ! -readable -print 2>/dev/null | head -5 || true)
  echo "::error::Free space in \$HOME: $(df -Pk "$HOME" 2>/dev/null | awk 'NR==2{print $4 " KB available of " $2 " KB"}')"
  exit 1
fi
# Online SQLite snapshot before additive schema changes. Private and checked.
sudo -n env PYTHONDONTWRITEBYTECODE=1 IACHAT_DB_BACKUP_TARGET="$recovery_dir/database-before.sqlite3" \
  /usr/bin/python3 "$stage/scripts/backup_iachat_db.py"
# Verify Google OAuth credentials privately before any service change.
# The original Google JSON is only used for consistency checks; never copied.
sudo -n python3 - <<'PY'
import json, os, stat
from pathlib import Path
root = Path("/etc/iachat")
json_path, env_path = root / "google-client.json", root / "google-oidc.env"
for path in (json_path, env_path):
    st = path.stat()
    assert stat.S_IMODE(st.st_mode) == 0o600 and st.st_uid == 0 and st.st_gid == 0 and st.st_size > 0, "google_credentials_permissions_invalid"
data = json.loads(json_path.read_text())
web = data.get("web")
assert isinstance(web, dict), "google_client_not_web"
env = {}
for raw in env_path.read_text().splitlines():
    line = raw.strip()
    if not line or line.startswith("#"):
        continue
    key, sep, value = line.partition("=")
    assert sep, "google_env_format_invalid"
    env[key.strip().removeprefix("export ").strip()] = value.strip().strip('"').strip("'")
assert env.get("IACHAT_GOOGLE_CLIENT_ID") and env.get("IACHAT_GOOGLE_CLIENT_SECRET"), "google_env_values_missing"
assert env.get("IACHAT_PUBLIC_ORIGIN") == "https://ia-chat.duckdns.org", "google_public_origin_invalid"
assert env["IACHAT_GOOGLE_CLIENT_ID"] == web.get("client_id"), "google_client_id_mismatch"
assert env["IACHAT_GOOGLE_CLIENT_SECRET"] == web.get("client_secret"), "google_client_secret_mismatch"
assert "https://ia-chat.duckdns.org/auth/google/callback" in web.get("redirect_uris", []), "google_redirect_mismatch"
print("GOOGLE_OIDC_PREFLIGHT: files present, root 0600, values and redirect consistent (secrets withheld)")
PY
deployed=1
# Same self-diagnosis for the release copy; a failure here rolls back.
install_log="$recovery_dir/install-rsync.log"
if ! rsync -a --checksum --exclude='.git/' --exclude='.venv/' --exclude='__pycache__/' --exclude='*.db' --exclude='*.db-*' --exclude='*.sqlite' --exclude='*.sqlite-*' --exclude='*.sqlite3' --exclude='*.sqlite3-*' --exclude='.env' --exclude='.env.*' "$stage/" "$app/" 2>"$install_log"; then
  echo "::error::Release copy into the application directory failed (rsync)."
  while IFS= read -r rsync_line; do
    echo "::error::rsync reported: ${rsync_line:0:300}"
  done < <(grep -v '^[[:space:]]*$' "$install_log" | head -5 || true)
  echo "::error::Free space in \$HOME: $(df -Pk "$HOME" 2>/dev/null | awk 'NR==2{print $4 " KB available of " $2 " KB"}')"
  exit 1
fi
"$app/.venv/bin/python" -m pip install -e "$app" --disable-pip-version-check -q
"$app/.venv/bin/python" -m compileall -q "$app/iachat"
# Local background-removal model (U2Netp). Best effort: IAchat also downloads
# it on first use; pre-downloading keeps the first request fast.
mkdir -p "$app/models"
if IACHAT_BG_MODEL_DIR="$app/models" "$app/.venv/bin/python" -c "from iachat.bg_tool import ensure_model; ensure_model()"; then
  echo "Recorte de fondo: modelo local listo"
else
  echo "::warning::No se pudo preparar el modelo de recorte de fondo; se descargará al primer uso."
fi
# Local OCR engines for photos and scanned PDFs. Best effort: missing
# packages must not block a release; the OCR answer reports unavailability.
if ! command -v tesseract >/dev/null 2>&1 || ! command -v pdftoppm >/dev/null 2>&1; then
  if sudo -n env DEBIAN_FRONTEND=noninteractive apt-get update -qq && \
     sudo -n env DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends \
       tesseract-ocr tesseract-ocr-spa poppler-utils >/dev/null 2>&1; then
    echo "OCR local: tesseract y poppler instalados"
  else
    echo "::warning::No se pudieron instalar los paquetes de OCR; la lectura de imágenes avisará que no está disponible."
  fi
fi
# Point IAchat at Router only (never echo credentials).
# A literal newline, not a backslash-n, is required in a systemd drop-in.
# IAchat talks only to Router: it must never receive direct provider keys.
router_env=""
for candidate in /etc/iachat-router.env /etc/iachat/router.env /etc/router-iachat.env; do
  if sudo -n test -s "$candidate"; then
    router_env="$candidate"
    break
  fi
done
if [[ -z "$router_env" ]]; then
  echo "::error::No Router credential file found (/etc/iachat-router.env)."
  exit 1
fi
# Validate permissions and required keys without printing secret values.
sudo -n python3 - "$router_env" <<'PY'
import stat
import sys
from pathlib import Path
path = Path(sys.argv[1])
assert stat.S_IMODE(path.stat().st_mode) == 0o600, "router_env_permissions_invalid"
cfg = {}
for raw in path.read_text().splitlines():
    line = raw.strip()
    if not line or line.startswith("#"):
        continue
    if line.startswith("export "):
        line = line[7:]
    key, sep, value = line.partition("=")
    assert sep, "router_env_format_invalid"
    cfg[key.strip()] = value.strip().strip('"').strip("'")
url = cfg.get("ROUTER_URL", "").rstrip("/")
if url:
    assert url in ("http://127.0.0.1:8010", "http://localhost:8010"), "router_url_not_loopback"
assert cfg.get("ROUTER_TOKEN"), "router_token_missing"
print("ROUTER_PREFLIGHT: token present, URL loopback or defaulted in the unit (values withheld)")
PY
# The credential file may carry only tokens (the current VM does), so pin the
# Router URL in the drop-in: an inherited value would be lost when this file is
# rewritten. Router is loopback-only (the health check below uses this exact
# address) and any ROUTER_URL declared in the credential file was already
# validated as loopback above. The URL is not a secret.
router_url="http://127.0.0.1:8010"
# Router must be healthy before IAchat is pointed at it. No inference is sent.
curl -fsS --max-time 5 http://127.0.0.1:8010/health >/dev/null || {
  echo "::error::Router health check failed; IAchat was not switched."
  exit 1
}
# Session signing key for browser cookies. Provisioned once as root 0600 and
# never printed: rotating it would silently log every user out. Google login
# and the password fallback both require it.
sudo -n python3 - <<'PYAUTH'
import os, secrets, stat
from pathlib import Path
path = Path("/etc/iachat/auth.env")
if not path.exists():
    path.touch(mode=0o600)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_TRUNC), "w") as handle:
        handle.write("IACHAT_AUTH_SECRET=%s\n" % secrets.token_urlsafe(48))
    os.chown(path, 0, 0)
path.chmod(0o600)
st = path.stat()
assert stat.S_IMODE(st.st_mode) == 0o600 and st.st_uid == 0 and st.st_gid == 0, "auth_env_permissions_invalid"
cfg = {}
for raw in path.read_text().splitlines():
    line = raw.strip()
    if line and not line.startswith("#") and "=" in line:
        key, _, value = line.partition("=")
        cfg[key.strip()] = value.strip().strip('"').strip("'")
assert len(cfg.get("IACHAT_AUTH_SECRET", "")) >= 32, "auth_secret_missing_or_short"
print("AUTH_SECRET_FILE: present, root 0600, value withheld")
PYAUTH
sudo -n install -d -m 755 /etc/systemd/system/iachat.service.d
# This file changes service behavior and must be reverted together with code.
# The private staging directory is removed by the EXIT trap; never log content.
if sudo -n test -e "$dropin"; then
  sudo -n cp -p "$dropin" "$dropin_backup"
  dropin_existed=1
fi
dropin_changed=1
printf '[Service]\nEnvironmentFile=%s\nEnvironmentFile=/etc/iachat/google-oidc.env\nEnvironmentFile=/etc/iachat/auth.env\nEnvironmentFile=-/etc/iachat/image.env\nEnvironmentFile=-/etc/iachat/audio.env\nEnvironment=ROUTER_URL=%s\nEnvironment=IACHAT_BACKEND=router\nEnvironment=IACHAT_BG_MODEL_DIR=%s/models\n' "$router_env" "$router_url" "$app" | sudo -n tee "$dropin" >/dev/null
sudo -n systemctl daemon-reload
sudo -n systemctl restart iachat
sudo -n systemctl is-active --quiet iachat
# /health checks process availability; no inference request is made.
"$app/.venv/bin/python" - <<'PY'
import os
import time
import urllib.request
for attempt in range(12):
    try:
        with urllib.request.urlopen(os.environ["IACHAT_CHECK_BASE"] + "/health", timeout=3) as response:
            if response.status == 200:
                print("IAchat deployment: health OK")
                break
    except Exception:
        pass
    time.sleep(1)
else:
    raise SystemExit("IAchat health check failed")
PY
# Readiness must verify that credentials reached IAchat, not only process health.
curl -fsS --max-time 10 "$base/ready" | grep -q '"mode":"router"'
test "$(curl -fsS "$base/" | grep -c 'id="projectScope"')" -ge 1 || { echo "Project selector missing from served app"; exit 1; }
# Explicit postdeploy checks: ensure the configured Router backend is active.
"$app/.venv/bin/python" - <<'PY'
import json
import os
import urllib.error
import urllib.request
base = os.environ["IACHAT_CHECK_BASE"]
def probe(path):
    try:
        with urllib.request.urlopen(base + path, timeout=10) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as exc:
        return exc.code, None
# /api/router/status is private by design. Use public /ready for
# Router-backend configuration; never bypass authentication for a smoke.
code, status = probe("/ready")
assert code == 200 and status.get("mode") == "router" and status.get("status") == "ready", "Router backend unavailable"
code, _ = probe("/api/router/status")
assert code == 401, "Private router status API not protected"
code, _ = probe("/api/conversations")
assert code == 401, "Private conversations API not protected"
print("Postdeploy: integrated readiness and private API protection OK (inference not verified)")
PY
# Report Google configuration without printing any credentials or claiming consent completed.
"$app/.venv/bin/python" - <<'PY'
import json
import os
import urllib.error
import urllib.request
from urllib.parse import urlsplit
base = os.environ["IACHAT_CHECK_BASE"]
with urllib.request.urlopen(base + "/auth/status", timeout=5) as response:
    status = json.load(response)
assert status["authenticated"] is False
assert status.get("google_enabled") is True, "google_oidc_not_loaded"
if status.get("google_enabled"):
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None
    opener = urllib.request.build_opener(NoRedirect)
    try:
        opener.open(base + "/auth/google/start", timeout=5)
        raise AssertionError("google_start_did_not_redirect")
    except urllib.error.HTTPError as exc:
        assert exc.code == 302
        assert urlsplit(exc.headers["Location"]).hostname == "accounts.google.com"
        assert "iachat_google_flow=" in exc.headers.get("Set-Cookie", "")
    print("GOOGLE_OIDC: configured, redirect and state cookie verified; real Google consent not verified")
else:
    print("GOOGLE_OIDC: not configured; Google Client ID/Secret and public origin required")
PY

# Always verify the bytes actually installed, not the dirty Git checkout HEAD.
# Live-provider E2E is explicitly opt-in: 429/503 quota exhaustion on FREE
# providers must not block a release whose deterministic CI and protected HTTP
# health/auth checks passed. This DOES NOT certify live inference.
expected_app_sha256="$(sha256sum "$stage/iachat/app.py" | cut -d ' ' -f 1)"
test "$(sha256sum "$app/iachat/app.py" | cut -d ' ' -f 1)" = "$expected_app_sha256" || {
  echo "::error::Installed app hash does not match release"
  exit 1
}
echo "IAchat release hash: verified"
if [[ "${IACHAT_RUN_LIVE_E2E:-0}" == "1" ]]; then
  sudo -n env PYTHONDONTWRITEBYTECODE=1 IACHAT_E2E_EXPECTED_APP_SHA256="$expected_app_sha256" \
    /usr/bin/python3 "$app/scripts/iachat_production_e2e.py" --launch
  echo "Live free-provider E2E: PASS"
else
  echo "Live free-provider E2E: NOT RUN (separate verification required)"
fi
# Daily snapshots are operational hygiene, not a release gate: a failure warns
# without rolling back a release whose HTTP/auth checks already passed.
if [[ -f "$stage/scripts/install_backup_timer.sh" ]]; then
  if sudo -n bash "$stage/scripts/install_backup_timer.sh" "$app"; then
    echo "Backup timer: installed (daily snapshot, retention applied)"
    # Prove the newest snapshot restores before trusting it. Non-fatal: the
    # release is already healthy and the drill touches only a temporary copy.
    if sudo -n env PYTHONDONTWRITEBYTECODE=1 python3 "$app/scripts/restore_drill.py"; then
      echo "Backup restore drill: OK (temporary copy removed)"
    else
      echo "::warning::Backup restore drill failed; inspect /var/backups/iachat."
    fi
  else
    echo "::warning::Backup timer not installed; IAchat is healthy but unattended."
  fi
fi
# The manual recovery job verifies the exact post-release systemd drop-in
# before restoring it. This marker is private and never printed in logs.
sudo -n sha256sum "$dropin" | awk '{print $1}' > "$stage/.dropin-deployed-sha256"
deployed=0
# Keep the snapshot store bounded: the three newest releases stay available for
# an authorized rollback and older copies are removed, so repeated deployments
# cannot exhaust the disk. Only this script's own private run-ID directories are
# touched, and a pruning problem never fails a release whose checks passed.
pruned=0
while IFS= read -r old_snapshot; do
  case "$old_snapshot" in
    "$recovery_base"/*)
      if rm -rf -- "$old_snapshot"; then
        pruned=$((pruned + 1))
      else
        echo "::warning::Could not prune old recovery snapshot: $old_snapshot"
      fi
      ;;
  esac
done < <(find "$recovery_base" -mindepth 1 -maxdepth 1 -type d -printf '%T@ %p\n' | sort -rn | tail -n +4 | cut -d' ' -f2-)
[[ "$pruned" -eq 0 ]] || echo "Recovery snapshots pruned: $pruned (three newest retained)"
echo "IAchat deployed successfully (HTTP/auth/CI verified; live inference NOT verified unless explicitly run)"
