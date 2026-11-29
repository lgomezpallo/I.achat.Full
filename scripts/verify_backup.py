"""Prove an IAchat snapshot is restorable without exposing its contents.

Read-only: opens the file exactly as a restore would, checks SQLite integrity and
foreign keys, and counts rows in the core tables. Prints counts only (never
usernames, titles, messages or memories) so the output is safe for logs.
"""
from __future__ import annotations
import sqlite3
import sys
from pathlib import Path
from urllib.parse import quote

# Fixed identifiers, never user input: safe to interpolate in the count queries.
CORE_TABLES = ("users", "conversations", "memories")


def verify_backup(path: Path) -> dict[str, int]:
    if not path.is_file() or path.stat().st_size == 0:
        raise RuntimeError("backup_missing_or_empty")
    uri = "file:" + quote(str(path), safe="/") + "?mode=ro"
    with sqlite3.connect(uri, uri=True, timeout=20) as connection:
        if connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise RuntimeError("integrity_check_failed")
        violations = connection.execute("PRAGMA foreign_key_check").fetchall()
        if violations:
            raise RuntimeError("foreign_key_check_failed")
        existing = {
            row[0] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")
        }
        if "conversations" not in existing:
            raise RuntimeError("not_an_iachat_database")
        return {
            name: connection.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
            for name in CORE_TABLES if name in existing
        }


def main() -> None:
    if len(sys.argv) != 2:
        print("usage: verify_backup.py PATH", flush=True)
        raise SystemExit(2)
    try:
        counts = verify_backup(Path(sys.argv[1]))
    except Exception as exc:
        print("Backup verification failed:", type(exc).__name__, flush=True)
        raise SystemExit(1) from None
    summary = " ".join(f"{name}={value}" for name, value in counts.items())
    print(f"IAchat backup verify: OK {summary}", flush=True)


if __name__ == "__main__":
    main()
