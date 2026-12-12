"""Reset one IAchat account password in SQLite.

The stored passwords are PBKDF2-SHA256 hashes: they cannot be read back, only
replaced. This script writes a new hash with the same format the app uses
(hex salt + ":" + digest), so the running service accepts it without a restart.

Never prints the password. Use it only on the machine that owns the database:

    python3 scripts/reset_user_password.py --db ~/Proyecto/Datos/IAchat/iachat.db --user admin

The password is asked once (or read from stdin) and must have at least 8
characters. The account must already exist; this script never creates users.
"""
from __future__ import annotations

import argparse
import getpass
import hashlib
import os
import secrets
import sqlite3
import sys
from pathlib import Path

ITERATIONS = 260000


def new_hash(password: str) -> str:
    """Return the salt:digest string the app stores and verifies."""
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), ITERATIONS).hex()
    return salt + ":" + digest


def reset_password(db_path: Path, username: str, password: str) -> None:
    if len(password) < 8:
        raise ValueError("password_too_short")
    if not db_path.is_file():
        raise ValueError("database_missing")
    username = username.strip().lower()
    with sqlite3.connect(str(db_path), timeout=20) as connection:
        row = connection.execute("SELECT username FROM users WHERE username=?", (username,)).fetchone()
        if row is None:
            raise ValueError("account_not_found")
        connection.execute("UPDATE users SET password_hash=? WHERE username=?", (new_hash(password), username))
        connection.commit()


def read_password(from_stdin: bool) -> str:
    if from_stdin:
        return sys.stdin.readline().rstrip("\r\n")
    first = getpass.getpass("Nueva contraseña: ")
    second = getpass.getpass("Repetir contraseña: ")
    if first != second:
        raise ValueError("password_mismatch")
    return first


def main() -> int:
    parser = argparse.ArgumentParser(description="Reset one IAchat account password.")
    parser.add_argument("--db", default=os.getenv("IACHAT_DB", ""), help="Path to iachat.db")
    parser.add_argument("--user", default="admin", help="Account to update (default: admin)")
    parser.add_argument("--stdin", action="store_true", help="Read the password from stdin instead of asking")
    args = parser.parse_args()

    if not args.db:
        print("ERROR: indicá --db o definí IACHAT_DB", file=sys.stderr)
        return 2
    try:
        password = read_password(args.stdin)
        reset_password(Path(args.db).expanduser(), args.user, password)
    except ValueError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    print(f"OK: contraseña actualizada para {args.user.strip().lower()}. Ya podés iniciar sesión.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
