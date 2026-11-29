"""Private consistent SQLite snapshots for IAchat; no user data in logs.

Two modes, both root-only because they read the running service environment:

* predeploy: ``IACHAT_DB_BACKUP_TARGET`` names one exact file, never replaced.
* scheduled: ``IACHAT_DB_BACKUP_DIR`` (or ``--scheduled``) writes a timestamped
  snapshot into a private directory and keeps the newest
  ``IACHAT_DB_BACKUP_KEEP`` (default 14), pruning older ones.
"""
from __future__ import annotations
import os
import re
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import subprocess
import sys
from urllib.parse import quote

DEFAULT_BACKUP_DIR = "/var/backups/iachat"
DEFAULT_KEEP = 14
# Fixed-width UTC name: lexical order is chronological order.
BACKUP_NAME = re.compile(r"^iachat-\d{8}T\d{6}Z\.db$")


def backup_database(db_path: Path, target: Path) -> None:
    """Create a private, consistent snapshot without replacing an existing file.

    The file must be 0600 *from creation*, not only after copying sensitive
    conversation content. O_EXCL prevents a symlink or concurrent replacement.
    This helper is independently testable without root or systemd.
    """
    uri = "file:" + quote(str(db_path), safe="/") + "?mode=ro"
    descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    os.close(descriptor)
    try:
        with sqlite3.connect(uri, uri=True, timeout=20) as source:
            with sqlite3.connect(str(target), timeout=20) as backup:
                source.backup(backup, pages=200, sleep=0.05)
        with sqlite3.connect(
            "file:" + quote(str(target), safe="/") + "?mode=ro",
            uri=True, timeout=20,
        ) as verify:
            if verify.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise RuntimeError("backup_integrity_failed")
    except BaseException:
        target.unlink(missing_ok=True)
        raise


def service_database_path() -> Path:
    """Resolve the database the running unit uses, without trusting defaults.

    The unit may run with a different working directory and an environment file,
    so the path is read from the live process instead of the backup job's own
    environment.
    """
    pid = int(subprocess.check_output(
        ["systemctl", "show", "iachat", "-p", "MainPID", "--value"],
        text=True, timeout=8).strip())
    if pid <= 1:
        raise RuntimeError("service_not_running")
    proc = Path(f"/proc/{pid}")
    variables = {}
    for entry in (proc / "environ").read_bytes().split(b"\x00"):
        if b"=" in entry:
            key, value = entry.split(b"=", 1)
            if key == b"IACHAT_DB":
                variables["IACHAT_DB"] = value.decode("utf-8", "surrogateescape")
    cwd = Path(os.readlink(str(proc / "cwd")))
    db_path = Path(variables.get("IACHAT_DB", "iachat.db"))
    if not db_path.is_absolute():
        db_path = cwd / db_path
    db_path = db_path.resolve()
    if not db_path.is_file():
        raise RuntimeError("service_database_missing")
    return db_path


def scheduled_target(directory: Path, now: datetime | None = None) -> Path:
    moment = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    return directory / f"iachat-{moment:%Y%m%dT%H%M%SZ}.db"


def prune_backups(directory: Path, keep: int) -> list[Path]:
    """Delete the oldest snapshots beyond ``keep``; leave every other file.

    Only names this tool creates are considered, so an operator's own copy in
    the same directory is never removed. Names are fixed-width UTC, so sorting
    them is chronological.
    """
    if keep < 1:
        raise RuntimeError("retention_must_be_positive")
    snapshots = sorted(
        entry for entry in directory.iterdir()
        if entry.is_file() and BACKUP_NAME.match(entry.name)
    )
    expired = snapshots[:-keep] if len(snapshots) > keep else []
    for path in expired:
        path.unlink(missing_ok=True)
    return expired


def _predeploy_main() -> None:
    target = Path(os.environ["IACHAT_DB_BACKUP_TARGET"]).absolute()
    if target.exists():
        raise RuntimeError("backup_target_already_exists")
    backup_database(service_database_path(), target)
    print("Predeploy SQLite online backup: OK (private, verified)", flush=True)


def _scheduled_main() -> None:
    directory = Path(os.environ.get("IACHAT_DB_BACKUP_DIR", DEFAULT_BACKUP_DIR)).absolute()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Snapshots hold full conversation history: keep the directory private even
    # if it already existed with wider permissions.
    directory.chmod(0o700)
    try:
        keep = int(os.environ.get("IACHAT_DB_BACKUP_KEEP", str(DEFAULT_KEEP)))
    except ValueError:
        raise RuntimeError("retention_invalid") from None
    if keep < 1:
        raise RuntimeError("retention_must_be_positive")
    target = scheduled_target(directory)
    if target.exists():
        raise RuntimeError("backup_target_already_exists")
    backup_database(service_database_path(), target)
    expired = prune_backups(directory, keep)
    print(
        f"IAchat scheduled backup: OK name={target.name} "
        f"kept={min(keep, len(list(directory.glob('iachat-*.db'))))} pruned={len(expired)}",
        flush=True,
    )


def main() -> None:
    if os.geteuid() != 0:
        raise RuntimeError("root_required_for_service_db_snapshot")
    if os.environ.get("IACHAT_DB_BACKUP_TARGET"):
        _predeploy_main()
        return
    if "--scheduled" in sys.argv[1:] or os.environ.get("IACHAT_DB_BACKUP_DIR"):
        _scheduled_main()
        return
    raise RuntimeError("backup_target_missing")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("SQLite backup failed:", type(exc).__name__, flush=True)
        sys.exit(1)
