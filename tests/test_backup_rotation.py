"""Scheduled IAchat snapshots: privacy, retention and restore-read checks."""
import importlib.util
import sqlite3
import stat
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BACKUP = ROOT / "scripts" / "backup_iachat_db.py"
VERIFY = ROOT / "scripts" / "verify_backup.py"
INSTALL = ROOT / "scripts" / "install_backup_timer.sh"
DRILL = ROOT / "scripts" / "restore_drill.py"


def load_backup():
    spec = importlib.util.spec_from_file_location("backup_iachat_db", BACKUP)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write_database(path: Path) -> None:
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE users (username TEXT PRIMARY KEY)")
        db.execute("CREATE TABLE conversations (id TEXT PRIMARY KEY, history TEXT NOT NULL)")
        db.execute("CREATE TABLE memories (id TEXT PRIMARY KEY, content TEXT NOT NULL)")
        db.execute("INSERT INTO users VALUES ('admin')")
        db.execute("INSERT INTO conversations VALUES ('c1', 'privado')")
        db.execute("INSERT INTO memories VALUES ('m1', 'recuerdo privado')")
        db.commit()


def test_backup_database_is_private_and_never_overwrites(tmp_path):
    module = load_backup()
    source = tmp_path / "live.db"
    write_database(source)
    target = tmp_path / "snapshot.db"

    module.backup_database(source, target)

    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    with sqlite3.connect(target) as db:
        assert db.execute("SELECT history FROM conversations").fetchone() == ("privado",)
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"

    with pytest.raises(FileExistsError):
        module.backup_database(source, target)
    with sqlite3.connect(target) as db:
        assert db.execute("SELECT COUNT(*) FROM conversations").fetchone()[0] == 1


def test_scheduled_target_uses_fixed_width_utc(tmp_path):
    module = load_backup()
    moment = datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
    assert module.scheduled_target(tmp_path, moment).name == "iachat-20260102T030405Z.db"


def test_prune_keeps_newest_snapshots_and_foreign_files(tmp_path):
    module = load_backup()
    directory = tmp_path / "snaps"
    directory.mkdir()
    start = datetime(2026, 1, 1, 3, 20, tzinfo=timezone.utc)
    names = []
    for index in range(4):
        snapshot = module.scheduled_target(directory, start + timedelta(days=index))
        snapshot.write_bytes(b"snapshot")
        names.append(snapshot.name)
    operator_copy = directory / "copia-del-operador.db"
    operator_copy.write_bytes(b"manual")

    expired = module.prune_backups(directory, 2)

    assert sorted(path.name for path in expired) == names[:2]
    assert sorted(path.name for path in directory.iterdir()) == [
        operator_copy.name, names[2], names[3],
    ]


def test_prune_refuses_zero_retention(tmp_path):
    module = load_backup()
    with pytest.raises(RuntimeError, match="retention_must_be_positive"):
        module.prune_backups(tmp_path, 0)


def test_verify_backup_counts_rows_without_leaking_content(tmp_path):
    module = load_backup()
    source = tmp_path / "live.db"
    write_database(source)
    snapshot = tmp_path / "snapshot.db"
    module.backup_database(source, snapshot)

    passed = subprocess.run(
        [sys.executable, str(VERIFY), str(snapshot)],
        capture_output=True, text=True, check=False,
    )

    assert passed.returncode == 0, passed.stdout + passed.stderr
    assert "users=1 conversations=1 memories=1" in passed.stdout
    assert "privado" not in passed.stdout

    corrupt = tmp_path / "corrupt.db"
    corrupt.write_bytes(b"no es una base sqlite")
    failed = subprocess.run(
        [sys.executable, str(VERIFY), str(corrupt)],
        capture_output=True, text=True, check=False,
    )
    assert failed.returncode == 1
    assert "Backup verification failed" in failed.stdout


def test_restore_drill_opens_a_copy_of_the_newest_snapshot(tmp_path):
    module = load_backup()
    source = tmp_path / "live.db"
    write_database(source)
    directory = tmp_path / "snaps"
    directory.mkdir()
    snapshot = module.scheduled_target(directory, datetime(2026, 1, 1, 3, 20, tzinfo=timezone.utc))
    module.backup_database(source, snapshot)

    passed = subprocess.run(
        [sys.executable, str(DRILL), str(directory)],
        capture_output=True, text=True, check=False,
    )

    assert passed.returncode == 0, passed.stdout + passed.stderr
    assert f"snapshot={snapshot.name}" in passed.stdout
    assert "conversations=1" in passed.stdout
    assert "privado" not in passed.stdout
    # The drill leaves the real snapshot untouched and no temporary copy behind.
    with sqlite3.connect(snapshot) as db:
        assert db.execute("SELECT COUNT(*) FROM conversations").fetchone()[0] == 1


def test_restore_drill_fails_without_snapshots(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    failed = subprocess.run(
        [sys.executable, str(DRILL), str(empty)],
        capture_output=True, text=True, check=False,
    )
    assert failed.returncode == 1
    assert "Restore drill failed" in failed.stdout


def test_timer_units_are_daily_and_bounded():
    script = INSTALL.read_text()
    assert "OnCalendar=*-*-* 03:20:00 UTC" in script
    assert "Persistent=true" in script
    assert "Type=oneshot" in script
    assert "IACHAT_DB_BACKUP_KEEP=$keep" in script
    assert "IACHAT_DB_BACKUP_DIR=$backup_dir" in script
