"""Non-destructive restore drill for the newest IAchat snapshot.

Copies a snapshot to a private temporary directory, opens the copy exactly as a
restore would (read-write, transaction start), checks integrity/foreign keys and
counts core rows, then removes the copy. Production is never touched and the
output never includes user data.
"""
from __future__ import annotations
import os
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from verify_backup import verify_backup  # noqa: E402  (sibling script)

DEFAULT_BACKUP_DIR = "/var/backups/iachat"


def newest_snapshot(directory: Path) -> Path:
    candidates = sorted(
        entry for entry in directory.glob("iachat-*.db") if entry.is_file()
    )
    if not candidates:
        raise RuntimeError("no_snapshots")
    return candidates[-1]


def drill(snapshot: Path) -> tuple[Path, dict[str, int]]:
    workdir = Path(tempfile.mkdtemp(prefix="iachat-restore-drill-"))
    try:
        target = workdir / "restored.db"
        shutil.copyfile(snapshot, target)
        target.chmod(0o600)
        counts = verify_backup(target)
        # A restored file must accept writes, or the service could not start
        # recording turns after a recovery. Roll back: the drill leaves no rows.
        with sqlite3.connect(target, timeout=20) as connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.rollback()
        return snapshot, counts
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def main() -> None:
    if len(sys.argv) > 2:
        print("usage: restore_drill.py [SNAPSHOT]", flush=True)
        raise SystemExit(2)
    directory = Path(
        sys.argv[1] if len(sys.argv) == 2
        else os.environ.get("IACHAT_DB_BACKUP_DIR", DEFAULT_BACKUP_DIR)
    ).absolute()
    try:
        if directory.is_dir():
            snapshot = newest_snapshot(directory)
        elif directory.is_file():
            snapshot = directory
        else:
            raise RuntimeError("snapshot_not_found")
        snapshot, counts = drill(snapshot)
    except Exception as exc:
        print("Restore drill failed:", type(exc).__name__, flush=True)
        raise SystemExit(1) from None
    summary = " ".join(f"{name}={value}" for name, value in counts.items())
    print(f"IAchat restore drill: OK snapshot={snapshot.name} {summary}", flush=True)


if __name__ == "__main__":
    main()
