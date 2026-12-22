from __future__ import annotations
import json
import sqlite3
import time
import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from threading import Lock
from .conversation_summary import build_summary

class ConversationStore:
    def __init__(self, path: str = "iachat.db") -> None:
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS conversations (id TEXT PRIMARY KEY, history TEXT NOT NULL)"
        )
        self._db.execute("CREATE TABLE IF NOT EXISTS conversation_index (id TEXT PRIMARY KEY, title TEXT NOT NULL, updated_at INTEGER NOT NULL)")
        self._db.execute("CREATE TABLE IF NOT EXISTS memories (id TEXT PRIMARY KEY, content TEXT NOT NULL, updated_at INTEGER NOT NULL)")
        self._db.execute("CREATE TABLE IF NOT EXISTS users (username TEXT PRIMARY KEY, password_hash TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1, admin INTEGER NOT NULL DEFAULT 0)")
        self._db.execute("CREATE TABLE IF NOT EXISTS oidc_identities (provider TEXT NOT NULL, subject TEXT NOT NULL, username TEXT NOT NULL UNIQUE, PRIMARY KEY(provider,subject), FOREIGN KEY(username) REFERENCES users(username))")
        for table in ("conversations", "conversation_index", "memories"):
            cols = {c[1] for c in self._db.execute(f"PRAGMA table_info({table})")}
            if "owner" not in cols:
                self._db.execute(f"ALTER TABLE {table} ADD COLUMN owner TEXT NOT NULL DEFAULT 'admin'")
        # Nullable project column: existing memories stay general.
        memory_cols = {c[1] for c in self._db.execute("PRAGMA table_info(memories)")}
        if "project" not in memory_cols:
            self._db.execute("ALTER TABLE memories ADD COLUMN project TEXT NOT NULL DEFAULT ''")
        index_cols = {c[1] for c in self._db.execute("PRAGMA table_info(conversation_index)")}
        if "project" not in index_cols:
            self._db.execute("ALTER TABLE conversation_index ADD COLUMN project TEXT NOT NULL DEFAULT ''")
        if "pinned" not in index_cols:
            self._db.execute("ALTER TABLE conversation_index ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0")
        if "archived" not in index_cols:
            self._db.execute("ALTER TABLE conversation_index ADD COLUMN archived INTEGER NOT NULL DEFAULT 0")
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS automatic_memory_log ("
            "id TEXT PRIMARY KEY, memory_id TEXT NOT NULL, owner TEXT NOT NULL, "
            "project TEXT NOT NULL, content TEXT NOT NULL, created_at INTEGER NOT NULL, "
            "undone INTEGER NOT NULL DEFAULT 0)"
        )
        event_cols = {c[1] for c in self._db.execute("PRAGMA table_info(automatic_memory_log)")}
        if "previous_content" not in event_cols:
            self._db.execute("ALTER TABLE automatic_memory_log ADD COLUMN previous_content TEXT")
        self._db.execute("CREATE TABLE IF NOT EXISTS image_attachments (id INTEGER PRIMARY KEY AUTOINCREMENT, conversation_id TEXT NOT NULL, owner TEXT NOT NULL, message_index INTEGER NOT NULL, filename TEXT NOT NULL, data_url TEXT NOT NULL)")
        self._db.execute("CREATE INDEX IF NOT EXISTS image_attachments_lookup ON image_attachments(conversation_id, owner, message_index)")
        # Extracted text of the latest attached document, bounded by the
        # upload path. Follow-up turns in the same conversation reuse it so
        # the assistant keeps seeing the book or file it is talking about.
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS conversation_documents ("
            "conversation_id TEXT NOT NULL, owner TEXT NOT NULL, "
            "content TEXT NOT NULL, updated_at INTEGER NOT NULL, "
            "PRIMARY KEY(conversation_id, owner))"
        )
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS conversation_summary_versions ("
            "owner TEXT NOT NULL, conversation_id TEXT NOT NULL, version INTEGER NOT NULL, "
            "summary_json TEXT NOT NULL, created_at INTEGER NOT NULL, "
            "PRIMARY KEY(owner,conversation_id,version))"
        )
        # A version is an immutable evidence checkpoint. The current scan
        # cursor advances independently, avoiding a new full ledger on every
        # ordinary message and preserving historical versions for auditing.
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS conversation_summary_state ("
            "owner TEXT NOT NULL, conversation_id TEXT NOT NULL, version INTEGER NOT NULL, "
            "summary_json TEXT NOT NULL, "
            "PRIMARY KEY(owner,conversation_id))"
        )
        # One row per owner and UTC day. Only turns that reach a model are
        # counted; the limit itself is configured outside the store.
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS usage_daily ("
            "owner TEXT NOT NULL, day TEXT NOT NULL, turns INTEGER NOT NULL DEFAULT 0, "
            "PRIMARY KEY(owner, day))"
        )
        # Minimal, owner-scoped audit trail: action names and short references,
        # never message content, credentials or provider output.
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS audit_log ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, owner TEXT NOT NULL, "
            "action TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '', created_at INTEGER NOT NULL)"
        )
        self._db.execute("CREATE INDEX IF NOT EXISTS idx_audit_log_created ON audit_log(id DESC)")
        # Read-only conversation links. Only a token hash would be stronger,
        # but the token is never logged and can be revoked at any time.
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS conversation_shares ("
            "token TEXT PRIMARY KEY, conversation_id TEXT NOT NULL, owner TEXT NOT NULL, "
            "created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL, "
            "revoked INTEGER NOT NULL DEFAULT 0)"
        )
        self._db.execute(
            "CREATE INDEX IF NOT EXISTS idx_conversation_shares_lookup "
            "ON conversation_shares(owner, conversation_id)"
        )
        # A share may cover a single message. NULL keeps the historical
        # whole-conversation behaviour for links created before this column.
        share_cols = {c[1] for c in self._db.execute("PRAGMA table_info(conversation_shares)")}
        if "message_index" not in share_cols:
            self._db.execute("ALTER TABLE conversation_shares ADD COLUMN message_index INTEGER")
        # Personal productivity rows. They are owner-scoped and never sent to
        # a model unless the user explicitly inserts their text in a message.
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS quick_notes ("
            "id TEXT PRIMARY KEY, owner TEXT NOT NULL, content TEXT NOT NULL, "
            "created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL)"
        )
        self._db.execute(
            "CREATE INDEX IF NOT EXISTS idx_quick_notes_owner "
            "ON quick_notes(owner, updated_at DESC)"
        )
        # due is a calendar date (YYYY-MM-DD), not an instant: a reminder must
        # not move to another day because of a server timezone.
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS reminders ("
            "id TEXT PRIMARY KEY, owner TEXT NOT NULL, content TEXT NOT NULL, "
            "due TEXT NOT NULL DEFAULT '', done INTEGER NOT NULL DEFAULT 0, "
            "created_at INTEGER NOT NULL)"
        )
        self._db.execute(
            "CREATE INDEX IF NOT EXISTS idx_reminders_owner "
            "ON reminders(owner, done, due)"
        )
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS prompt_templates ("
            "id TEXT PRIMARY KEY, owner TEXT NOT NULL, title TEXT NOT NULL, "
            "body TEXT NOT NULL, created_at INTEGER NOT NULL)"
        )
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS project_instructions ("
            "owner TEXT NOT NULL, project TEXT NOT NULL, "
            "instructions TEXT NOT NULL, updated_at INTEGER NOT NULL, "
            "PRIMARY KEY(owner, project))"
        )
        self._db.commit()
        self._lock = Lock()

    @staticmethod
    def _digest(password: str, salt: str) -> str:
        return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 260000).hex()

    def create_user(self, username: str, password: str, admin: bool = False) -> bool:
        salt = secrets.token_hex(16)
        encoded = salt + ":" + self._digest(password, salt)
        with self._lock:
            try:
                self._db.execute("INSERT INTO users(username,password_hash,admin) VALUES(?,?,?)", (username, encoded, int(admin)))
                self._db.commit()
                return True
            except sqlite3.IntegrityError:
                # A failed INSERT leaves the SQLite transaction open. Without
                # rollback, the next durable conversation write fails at
                # BEGIN IMMEDIATE with "cannot start a transaction".
                self._db.rollback()
                return False

    def get_or_create_oidc_user(self, provider: str, subject: str) -> str:
        """Persist the verified provider subject; never link accounts by email."""
        if provider != "google" or not isinstance(subject, str) or not 1 <= len(subject) <= 255:
            raise ValueError("invalid_identity")
        with self._lock:
            row = self._db.execute(
                "SELECT u.username,u.enabled FROM oidc_identities i JOIN users u "
                "ON u.username=i.username WHERE i.provider=? AND i.subject=?",
                (provider, subject),
            ).fetchone()
            if row:
                if not row[1]:
                    raise ValueError("account_disabled")
                return row[0]
            username = "g_" + secrets.token_hex(12)
            salt = secrets.token_hex(16)
            # OIDC users have an unknown random password and cannot log in by password.
            password_hash = salt + ":" + self._digest(secrets.token_urlsafe(48), salt)
            try:
                self._db.execute(
                    "INSERT INTO users(username,password_hash,enabled,admin) VALUES(?,?,1,0)",
                    (username, password_hash),
                )
                self._db.execute(
                    "INSERT INTO oidc_identities(provider,subject,username) VALUES(?,?,?)",
                    (provider, subject, username),
                )
                self._db.commit()
            except Exception:
                self._db.rollback()
                raise
            return username

    def verify_user(self, username: str, password: str) -> bool:
        row = self._db.execute("SELECT password_hash FROM users WHERE username=? AND enabled=1", (username,)).fetchone()
        if row is None:
            return False
        salt, expected = row[0].split(":", 1)
        return secrets.compare_digest(self._digest(password, salt), expected)

    def get_user(self, username: str) -> dict | None:
        row = self._db.execute("SELECT username, enabled, admin FROM users WHERE username=?", (username,)).fetchone()
        return {"username": row[0], "enabled": bool(row[1]), "admin": bool(row[2])} if row else None

    def list_users(self) -> list[dict]:
        rows = self._db.execute("SELECT username,enabled,admin FROM users ORDER BY username").fetchall()
        return [{"username": r[0], "enabled": bool(r[1]), "admin": bool(r[2])} for r in rows]

    def set_enabled(self, username: str, enabled: bool) -> bool:
        with self._lock:
            cursor = self._db.execute("UPDATE users SET enabled=? WHERE username=? AND admin=0", (int(enabled), username))
            self._db.commit()
            return cursor.rowcount > 0

    def change_password(self, username: str, password: str) -> None:
        salt = secrets.token_hex(16)
        with self._lock:
            self._db.execute("UPDATE users SET password_hash=? WHERE username=?", (salt + ":" + self._digest(password, salt), username))
            self._db.commit()

    def exists(self, conversation_id: str, owner: str = "admin") -> bool:
        # Do not expose a conversation created in an uncommitted transaction
        # on this shared SQLite connection.
        with self._lock:
            row = self._db.execute(
                "SELECT 1 FROM conversations WHERE id=? AND owner=?",
                (conversation_id, owner),
            ).fetchone()
        return row is not None

    def get(self, conversation_id: str, owner: str = "admin") -> list[dict[str, object]] | None:
        # Serialize reads with writers sharing this SQLite connection, so a
        # concurrent request cannot observe an uncommitted transcript.
        with self._lock:
            row = self._db.execute("SELECT history FROM conversations WHERE id=? AND owner=?", (conversation_id, owner)).fetchone()
        if not row:
            return None
        data = json.loads(row[0])
        history: list[dict[str, object]] = []
        for item in data:
            record: dict[str, object] = {
                "role": str(item["role"]), "content": str(item["content"]),
            }
            if record["role"] == "assistant":
                sources = item.get("web_sources")
                if isinstance(sources, list):
                    # These URLs were obtained by the server-side web tool;
                    # never reconstruct references from the model's prose.
                    record["web_sources"] = [
                        {key: source[key] for key in (
                            "title", "url", "evidence_type", "rss_publisher_unverified"
                        ) if isinstance(source.get(key), str)}
                        for source in sources[:10]
                        if isinstance(source, dict)
                        and isinstance(source.get("url"), str)
                        and source["url"].startswith("https://")
                    ]
                duration = item.get("elapsed_ms")
                if isinstance(duration, int) and not isinstance(duration, bool) and 0 <= duration <= 900000:
                    record["elapsed_ms"] = duration
                completed = item.get("completed_at")
                if isinstance(completed, str) and len(completed) <= 40 and "T" in completed:
                    record["completed_at"] = completed
            history.append(record)
        return history

    def save_document_context(self, conversation_id: str, owner: str, content: str) -> None:
        """Remember extracted attachment text for later turns, bounded."""
        value = str(content or "")[:240_000]
        if not value.strip():
            return
        with self._lock, self._db:
            self._db.execute("BEGIN IMMEDIATE")
            self._db.execute(
                "INSERT INTO conversation_documents(conversation_id,owner,content,updated_at) "
                "VALUES(?,?,?,?) ON CONFLICT(conversation_id,owner) DO UPDATE SET "
                "content=excluded.content, updated_at=excluded.updated_at",
                (conversation_id, owner, value, int(time.time())),
            )

    def document_context(self, conversation_id: str, owner: str = "admin") -> str:
        """Return the stored attachment text for this conversation, if any."""
        with self._lock:
            row = self._db.execute(
                "SELECT content FROM conversation_documents WHERE conversation_id=? AND owner=?",
                (conversation_id, owner),
            ).fetchone()
        return row[0] if row else ""

    def images_for_conversation(self, conversation_id: str, owner: str = "admin") -> list[dict]:
        with self._lock:
            rows = self._db.execute("SELECT message_index, filename, data_url FROM image_attachments WHERE conversation_id=? AND owner=? ORDER BY message_index,id", (conversation_id, owner)).fetchall()
        return [{"message_index": r[0], "filename": r[1], "data_url": r[2]} for r in rows]

    def save_images(self, conversation_id: str, owner: str, message_index: int, images: list[str], names: list[str]) -> None:
        """Attach images only to an existing, committed user turn.

        The chat endpoint normally uses put(..., image_attachments=...) to
        commit the turn and images together. Guard this legacy method too:
        silently zipping mismatched lists or inserting orphan images would
        make a later backup incomplete or attach files to the wrong owner.
        """
        if len(images) != len(names):
            raise ValueError("image_attachment_count_mismatch")
        if not images:
            return
        if type(message_index) is not int or message_index < 0:
            raise ValueError("invalid_image_message_index")
        with self._lock, self._db:
            self._db.execute("BEGIN IMMEDIATE")
            row = self._db.execute(
                "SELECT history FROM conversations WHERE id=? AND owner=?",
                (conversation_id, owner),
            ).fetchone()
            if row is None:
                raise ValueError("image_conversation_not_found")
            history = json.loads(row[0])
            if message_index >= len(history) or history[message_index].get("role") != "user":
                raise ValueError("image_attachments_require_user_turn")
            # Legacy callers must not append or silently duplicate images on
            # an already committed turn. The check and insert share BEGIN
            # IMMEDIATE so a second process cannot race the first writer.
            already_attached = self._db.execute(
                "SELECT 1 FROM image_attachments WHERE conversation_id=? AND owner=? "
                "AND message_index=? LIMIT 1",
                (conversation_id, owner, message_index),
            ).fetchone()
            if already_attached:
                raise ValueError("image_attachments_already_saved")
            self._db.executemany(
                "INSERT INTO image_attachments(conversation_id,owner,message_index,filename,data_url) "
                "VALUES(?,?,?,?,?)",
                [(conversation_id, owner, message_index, name, image)
                 for name, image in zip(names, images)],
            )

    def list_conversations(self, owner: str = "admin", project: str | None = None,
                           include_archived: bool = False) -> list[dict]:
        with self._lock:
            rows = self._db.execute(
                "SELECT c.id, COALESCE(i.title, 'Conversación'), COALESCE(i.updated_at, 0), "
                "COALESCE(i.project, ''), COALESCE(i.pinned, 0), COALESCE(i.archived, 0) "
                "FROM conversations c LEFT JOIN conversation_index i "
                "ON i.id=c.id AND i.owner=c.owner "
                "WHERE c.owner=? ORDER BY COALESCE(i.archived, 0) ASC, "
                "COALESCE(i.pinned, 0) DESC, COALESCE(i.updated_at, 0) DESC, c.rowid DESC", (owner,)
            ).fetchall()
        return [
            {"id": r[0], "title": r[1], "updated_at": r[2], "project": r[3],
             "pinned": bool(r[4]), "archived": bool(r[5])}
            for r in rows
            if (project is None or r[3] == project)
            and (include_archived or not r[5])
        ]

    def put(self, conversation_id: str, history: list[dict[str, str]], owner: str = "admin", project: str = "", image_attachments: list[tuple[str, str]] | None = None) -> None:
        """Append-only message text, plus atomic versioned extractive summary.

        Reject stale concurrent writers rather than silently losing conversation
        turns. Existing metadata is retained when older clients omit it.
        """
        with self._lock, self._db:
            # Serialize competing writers across SQLite connections/processes.
            self._db.execute("BEGIN IMMEDIATE")
            existing = self._db.execute(
                "SELECT history,owner FROM conversations WHERE id=?", (conversation_id,)
            ).fetchone()
            history = [dict(item) for item in history]
            if existing:
                if existing[1] != owner:
                    raise ValueError("conversation_owner_mismatch")
                old = json.loads(existing[0])
                if len(history) < len(old) or any(
                    item.get("role") != old_item.get("role")
                    or item.get("content") != old_item.get("content")
                    for item, old_item in zip(history, old)
                ):
                    raise ValueError("conversation_history_conflict")
                # Existing turns are immutable, including their metadata.
                # The public getter intentionally filters some metadata, so
                # appending through it must preserve the original stored JSON.
                # setdefault() let a caller silently replace an existing
                # attachment/model/source field while keeping role/text intact.
                for index, old_item in enumerate(old):
                    history[index] = old_item
            # Existing installations may not yet have a state row; fall back
            # to the latest legacy checkpoint without changing its contents.
            row = self._db.execute(
                "SELECT version,summary_json FROM conversation_summary_state "
                "WHERE owner=? AND conversation_id=?",
                (owner, conversation_id),
            ).fetchone()
            if row is None:
                row = self._db.execute(
                    "SELECT version,summary_json FROM conversation_summary_versions "
                    "WHERE owner=? AND conversation_id=? ORDER BY version DESC LIMIT 1",
                    (owner, conversation_id),
                ).fetchone()
            # A malformed current cursor must never block appending durable
            # messages. Reconstruct from the authoritative transcript; the
            # immutable historical checkpoint remains available for audit.
            try:
                previous = json.loads(row[1]) if row else None
                if previous is not None and (
                    not isinstance(previous, dict)
                    or (previous.get("format_version") == 2 and (
                        type(previous.get("processed_count")) is not int
                        or previous["processed_count"] < 0
                        or not isinstance(previous.get("prefix_hash"), str)
                        or not isinstance(previous.get("items"), list)
                        or any(
                            not isinstance(item, dict)
                            or type(item.get("source_index")) is not int
                            or not isinstance(item.get("kind"), str)
                            or not isinstance(item.get("quote"), str)
                            for item in previous["items"]
                        )
                    ))
                ):
                    previous = None
            except (TypeError, ValueError):
                previous = None
            # A syntactically valid cursor can still contain fabricated or
            # omitted quotes while retaining a correct transcript prefix hash.
            # Verify its entire evidence ledger against the immutable old
            # transcript before using it for incremental append. Otherwise a
            # forged quote survives every subsequent put() and can enter the
            # next model context even after get_summary() flagged corruption.
            if previous is not None:
                canonical_previous = build_summary(old) if existing else None
                if canonical_previous is None or any(
                    previous.get(key) != canonical_previous[key]
                    for key in ("format_version", "processed_count", "prefix_hash", "items")
                ):
                    previous = None
            summary = build_summary(history, previous)
            payload = json.dumps(history, ensure_ascii=False)
            self._db.execute(
                "INSERT INTO conversations(id, history, owner) VALUES(?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET history=excluded.history WHERE conversations.owner=excluded.owner",
                (conversation_id, payload, owner),
            )
            title = next((m["content"][:80] for m in history if m.get("role") == "user"), "Conversación")
            self._db.execute(
                "INSERT INTO conversation_index(id, title, updated_at, owner, project) VALUES(?, ?, ?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET updated_at=excluded.updated_at WHERE conversation_index.owner=excluded.owner",
                (conversation_id, title, int(time.time()), owner, project),
            )
            # A summary version represents a change in remembered evidence,
            # not every appended assistant reply or ordinary chat message.
            # Advance only the scan cursor in the current snapshot when no
            # evidence changed. This prevents an unbounded copy of the same
            # 120-item ledger on every turn while retaining incremental scans.
            evidence_changed = (
                row is None
                or previous is None
                or summary.get("format_version") != previous.get("format_version")
                or summary["items"] != previous["items"]
            )
            if evidence_changed:
                self._db.execute(
                    "INSERT INTO conversation_summary_versions(owner,conversation_id,version,summary_json,created_at) "
                    "VALUES(?,?,?,?,?)",
                    (owner, conversation_id, (row[0] + 1) if row else 1,
                     json.dumps(summary, ensure_ascii=False), int(time.time())),
                )
            # Update only the mutable cursor. Historical evidence versions
            # remain byte-for-byte unchanged, including prefix hashes.
            current_version = (row[0] + 1) if evidence_changed and row else (1 if row is None else row[0])
            self._db.execute(
                "INSERT INTO conversation_summary_state(owner,conversation_id,version,summary_json) "
                "VALUES(?,?,?,?) ON CONFLICT(owner,conversation_id) DO UPDATE SET "
                "version=excluded.version,summary_json=excluded.summary_json",
                (owner, conversation_id, current_version, json.dumps(summary, ensure_ascii=False)),
            )
            # Keep image bytes and the corresponding user turn in the SAME
            # transaction. A provider error must not orphan an attachment.
            if image_attachments:
                if existing and len(history) <= len(old):
                    raise ValueError("image_attachments_require_new_user_turn")
                if not history or history[-1].get("role") != "user":
                    raise ValueError("image_attachments_require_user_turn")
                self._db.executemany(
                    "INSERT INTO image_attachments(conversation_id,owner,message_index,filename,data_url) "
                    "VALUES(?,?,?,?,?)",
                    [(conversation_id, owner, len(history) - 1, name, data_url)
                     for name, data_url in image_attachments],
                )

    def get_summary(self, conversation_id: str, owner: str = "admin") -> dict | None:
        """Return only evidence consistent with the authoritative transcript.

        A stale, malformed or tampered cursor must not inject invented memories
        into the next model prompt. Rebuild in memory without rewriting audit
        checkpoints; the next append will persist a corrected state/version.
        """
        with self._lock:
            row = self._db.execute(
                "SELECT version,summary_json FROM conversation_summary_state "
                "WHERE owner=? AND conversation_id=?",
                (owner, conversation_id),
            ).fetchone()
            if row is None:
                row = self._db.execute(
                    "SELECT version,summary_json FROM conversation_summary_versions "
                    "WHERE owner=? AND conversation_id=? ORDER BY version DESC LIMIT 1",
                    (owner, conversation_id),
                ).fetchone()
            transcript = self._db.execute(
                "SELECT history FROM conversations WHERE id=? AND owner=?",
                (conversation_id, owner),
            ).fetchone()
        if not row or not transcript:
            return None
        # Comparing the complete extractive ledger (not just its prefix hash)
        # detects both changed transcripts and fabricated/omitted summary items.
        history = json.loads(transcript[0])
        canonical = build_summary(history)
        try:
            stored = json.loads(row[1])
        except (TypeError, ValueError):
            stored = None
        if not isinstance(stored, dict) or any(
            stored.get(key) != canonical[key]
            for key in ("format_version", "processed_count", "prefix_hash", "items")
        ):
            return {"version": row[0], **canonical, "integrity_rebuilt": True}
        return {"version": row[0], **stored}

    def conversation_project(self, conversation_id: str, owner: str = "admin") -> str | None:
        with self._lock:
            row = self._db.execute(
                "SELECT i.project FROM conversation_index i JOIN conversations c ON c.id=i.id "
                "WHERE i.id=? AND c.owner=? AND i.owner=?", (conversation_id, owner, owner)
            ).fetchone()
        return row[0] if row else None

    def move_conversation(self, conversation_id: str, project: str, owner: str = "admin") -> bool:
        with self._lock:
            cursor = self._db.execute(
                "UPDATE conversation_index SET project=? WHERE id=? AND owner=? "
                "AND EXISTS(SELECT 1 FROM conversations WHERE id=? AND owner=?)",
                (project, conversation_id, owner, conversation_id, owner))
            self._db.commit()
            return cursor.rowcount > 0

    def set_conversation_title(self, conversation_id: str, title: str, owner: str = "admin") -> bool:
        with self._lock:
            cursor = self._db.execute(
                "UPDATE conversation_index SET title=? WHERE id=? AND owner=? "
                "AND EXISTS(SELECT 1 FROM conversations WHERE id=? AND owner=?)",
                (title, conversation_id, owner, conversation_id, owner))
            self._db.commit()
            return cursor.rowcount > 0

    def set_conversation_pinned(self, conversation_id: str, value: bool, owner: str = "admin") -> bool:
        return self._set_index_flag(conversation_id, owner, "pinned", value)

    def set_conversation_archived(self, conversation_id: str, value: bool, owner: str = "admin") -> bool:
        return self._set_index_flag(conversation_id, owner, "archived", value)

    def _set_index_flag(self, conversation_id: str, owner: str, column: str, value: bool) -> bool:
        # Column names are fixed here; never interpolate caller input.
        if column not in ("pinned", "archived"):
            raise ValueError("invalid_conversation_flag")
        with self._lock:
            cursor = self._db.execute(
                f"UPDATE conversation_index SET {column}=? WHERE id=? AND owner=? "
                "AND EXISTS(SELECT 1 FROM conversations WHERE id=? AND owner=?)",
                (int(bool(value)), conversation_id, owner, conversation_id, owner))
            self._db.commit()
            return cursor.rowcount > 0

    def replace_last_answer(self, conversation_id: str, owner: str, record: dict) -> list[dict] | None:
        """Swap the last assistant record for a regenerated one.

        Only the model output changes; the user turn and the extractive summary
        remain authoritative. Existing earlier turns stay byte-for-byte intact.
        """
        with self._lock, self._db:
            self._db.execute("BEGIN IMMEDIATE")
            row = self._db.execute(
                "SELECT history FROM conversations WHERE id=? AND owner=?",
                (conversation_id, owner)).fetchone()
            if row is None:
                return None
            history = json.loads(row[0])
            if not history or history[-1].get("role") != "assistant":
                return None
            history[-1] = record
            self._db.execute(
                "UPDATE conversations SET history=? WHERE id=? AND owner=?",
                (json.dumps(history, ensure_ascii=False), conversation_id, owner))
            self._db.execute(
                "UPDATE conversation_index SET updated_at=? WHERE id=? AND owner=?",
                (int(time.time()), conversation_id, owner))
            return history

    def edit_last_user_message(self, conversation_id: str, owner: str, content: str) -> bool:
        """Replace the last user turn and drop its answer so it can be re-run.

        Image attachments keep their message index; the extractive summary is
        rebuilt lazily by get_summary()/put() because a user quote changed.
        """
        with self._lock, self._db:
            self._db.execute("BEGIN IMMEDIATE")
            row = self._db.execute(
                "SELECT history FROM conversations WHERE id=? AND owner=?",
                (conversation_id, owner)).fetchone()
            if row is None:
                return False
            history = json.loads(row[0])
            if (len(history) < 2 or history[-1].get("role") != "assistant"
                    or history[-2].get("role") != "user"):
                return False
            history = history[:-1]
            history[-1] = {**history[-1], "content": content}
            self._db.execute(
                "UPDATE conversations SET history=? WHERE id=? AND owner=?",
                (json.dumps(history, ensure_ascii=False), conversation_id, owner))
            self._db.execute(
                "UPDATE conversation_index SET updated_at=? WHERE id=? AND owner=?",
                (int(time.time()), conversation_id, owner))
            return True

    def delete(self, conversation_id: str, owner: str = "admin") -> bool:
        """Delete all conversation records atomically, never a partial history.

        A failing attachment/summary cleanup must roll back the transcript
        deletion as well, including when another SQLite connection is active.
        """
        with self._lock, self._db:
            self._db.execute("BEGIN IMMEDIATE")
            cursor = self._db.execute(
                "DELETE FROM conversations WHERE id=? AND owner=?",
                (conversation_id, owner),
            )
            self._db.execute(
                "DELETE FROM conversation_index WHERE id=? AND owner=?",
                (conversation_id, owner),
            )
            self._db.execute(
                "DELETE FROM image_attachments WHERE conversation_id=? AND owner=?",
                (conversation_id, owner),
            )
            self._db.execute(
                "DELETE FROM conversation_documents WHERE conversation_id=? AND owner=?",
                (conversation_id, owner),
            )
            self._db.execute(
                "DELETE FROM conversation_summary_versions WHERE conversation_id=? AND owner=?",
                (conversation_id, owner),
            )
            self._db.execute(
                "DELETE FROM conversation_summary_state WHERE conversation_id=? AND owner=?",
                (conversation_id, owner),
            )
            # Revoke rather than delete so the owner keeps an audit trail of
            # links that used to be public.
            self._db.execute(
                "UPDATE conversation_shares SET revoked=1 WHERE conversation_id=? AND owner=?",
                (conversation_id, owner),
            )
            return cursor.rowcount > 0

    def search_conversations(self, query: str, owner: str = "admin", limit: int = 25, project: str | None = None) -> list[dict]:
        """Owner-scoped literal text search; never sends conversation content to a model."""
        needle = query.strip().casefold()
        if len(needle) < 2:
            return []
        matches = []
        for info in self.list_conversations(owner, project):
            history = self.get(info["id"], owner) or []
            hits = [index for index, message in enumerate(history)
                    if needle in str(message.get("content", "")).casefold()]
            if not hits and needle not in info["title"].casefold():
                continue
            if hits:
                excerpt = str(history[hits[0]].get("content", ""))
                pos = excerpt.casefold().find(needle)
                start = max(0, pos - 70)
                snippet = excerpt[start:start + 210]
                matches.append({**info, "excerpt": snippet,
                                "message_index": hits[0], "hit_count": len(hits)})
            else:
                matches.append({**info, "excerpt": info["title"],
                                "message_index": None, "hit_count": 0})
            if len(matches) >= limit:
                break
        return matches

    def list_memories(self, owner: str = "admin", project: str | None = None) -> list[dict]:
        with self._lock:
            rows = self._db.execute("SELECT id, content, updated_at, project FROM memories WHERE owner=? ORDER BY updated_at DESC, id", (owner,)).fetchall()
        return [{"id": row[0], "content": row[1], "updated_at": row[2], "project": row[3]} for row in rows if project is None or row[3] == "" or row[3] == project]

    def save_memory(self, memory_id: str, content: str, owner: str = "admin", project: str = "") -> None:
        with self._lock:
            self._db.execute(
                "INSERT INTO memories (id, content, updated_at, owner, project) VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET content=excluded.content, updated_at=excluded.updated_at, project=excluded.project WHERE memories.owner=excluded.owner",
                (memory_id, content, int(time.time()), owner, project),
            )
            self._db.commit()

    def save_explicit_memory(self, memory_id: str, content: str, owner: str = "admin", project: str = "") -> bool:
        """Atomically store an explicit user-requested memory, without auto-learning audit.

        A preflight list_memories() check can race another request or process.
        BEGIN IMMEDIATE makes the deduplication and insert one SQLite operation.
        General memories are visible within projects; another owner's memories
        never participate in the comparison.
        """
        def normalized(value: str) -> str:
            return " ".join(value.split()).strip().rstrip(" .!?¿¡").casefold()

        with self._lock, self._db:
            self._db.execute("BEGIN IMMEDIATE")
            rows = self._db.execute(
                "SELECT content FROM memories WHERE owner=? AND (project=? OR project='')",
                (owner, project),
            ).fetchall()
            if any(normalized(row[0]) == normalized(content) for row in rows):
                return False
            self._db.execute(
                "INSERT INTO memories(id,content,updated_at,owner,project) VALUES(?,?,?,?,?)",
                (memory_id, content, int(time.time()), owner, project),
            )
            return True

    def save_automatic_memory(self, memory_id: str, content: str, owner: str = "admin", project: str = "") -> bool:
        """Commit a unique automatic preference and its audit entry together.

        The preliminary lookup in auto_memory.learn() is advisory only: two
        simultaneous chat requests can both see no memory. Check again under
        SQLite's cross-process write lock to prevent duplicate memories and
        duplicate audit events. Global preferences apply to every project.
        """
        import re

        def normalized(value: str) -> str:
            return re.sub(r"\s+", " ", value).strip().rstrip(" .!?¿¡").casefold()

        with self._lock, self._db:
            self._db.execute("BEGIN IMMEDIATE")
            rows = self._db.execute(
                "SELECT content FROM memories WHERE owner=? AND (project=? OR project='')",
                (owner, project),
            ).fetchall()
            if any(normalized(row[0]) == normalized(content) for row in rows):
                return False
            now = int(time.time())
            self._db.execute(
                "INSERT INTO memories(id,content,updated_at,owner,project) VALUES(?,?,?,?,?)",
                (memory_id, content, now, owner, project))
            self._db.execute(
                "INSERT INTO automatic_memory_log(id,memory_id,owner,project,content,created_at) "
                "VALUES(?,?,?,?,?,?)",
                (memory_id, memory_id, owner, project, content, now))
            return True

    def replace_automatic_memory(self, memory_id: str, old: str, new: str, owner: str, project: str) -> bool:
        """Compare-and-swap an automatic memory, preserving a reversible event."""
        with self._lock, self._db:
            # Serialize compare-and-swap with writers in other processes.
            self._db.execute("BEGIN IMMEDIATE")
            row = self._db.execute(
                "SELECT content,project FROM memories WHERE id=? AND owner=?",
                (memory_id, owner)).fetchone()
            if not row or row[0] != old or row[1] != project:
                return False
            # A preference may be corrected more than once. Only replace the
            # latest *active* audited value, never an intervening manual edit.
            latest = self._db.execute(
                "SELECT content,project FROM automatic_memory_log "
                "WHERE memory_id=? AND owner=? AND undone=0 "
                "ORDER BY created_at DESC,rowid DESC LIMIT 1",
                (memory_id, owner)).fetchone()
            if latest != (old, project):
                return False
            self._db.execute(
                "UPDATE memories SET content=?,updated_at=? WHERE id=? AND owner=? AND project=?",
                (new, int(time.time()), memory_id, owner, project))
            self._db.execute(
                "INSERT INTO automatic_memory_log(id,memory_id,owner,project,content,created_at,previous_content) "
                "VALUES(?,?,?,?,?,?,?)",
                (secrets.token_hex(16), memory_id, owner, project, new, int(time.time()), old))
            return True

    def list_automatic_memory_log(self, owner: str = "admin", limit: int = 50) -> list[dict]:
        with self._lock:
            rows = self._db.execute(
                "SELECT id, memory_id, project, content, created_at, undone, previous_content "
                "FROM automatic_memory_log WHERE owner=? ORDER BY created_at DESC, rowid DESC LIMIT ?",
                (owner, limit)).fetchall()
        return [{"id": row[0], "memory_id": row[1], "project": row[2],
                 "content": row[3], "created_at": row[4], "undone": bool(row[5]), "previous_content": row[6]} for row in rows]

    def undo_automatic_memory(self, event_id: str, owner: str = "admin") -> bool:
        """Undo only if the remembered text is unchanged; never delete a user's edit."""
        with self._lock, self._db:
            # Do not delete/revert a memory unless its audit event can also
            # be marked undone in the same committed transaction.
            self._db.execute("BEGIN IMMEDIATE")
            row = self._db.execute(
                "SELECT memory_id,content FROM automatic_memory_log "
                "WHERE id=? AND owner=? AND undone=0", (event_id, owner)).fetchone()
            if row is None:
                return False
            current = self._db.execute(
                "SELECT content,project FROM memories WHERE id=? AND owner=?", (row[0], owner)).fetchone()
            event = self._db.execute(
                "SELECT content,previous_content,project FROM automatic_memory_log WHERE id=? AND owner=?",
                (event_id, owner)).fetchone()
            if current is None or event is None or current != (event[0], event[2]):
                return False
            # Undo only the newest active event. An older event can contain
            # identical text after A -> B -> A corrections; undoing it would
            # otherwise erase a newer preference and corrupt the audit chain.
            latest = self._db.execute(
                "SELECT id FROM automatic_memory_log "
                "WHERE memory_id=? AND owner=? AND undone=0 "
                "ORDER BY created_at DESC,rowid DESC LIMIT 1",
                (row[0], owner)).fetchone()
            if latest is None or latest[0] != event_id:
                return False
            if event[1] is None:
                self._db.execute("DELETE FROM memories WHERE id=? AND owner=?", (row[0], owner))
            else:
                self._db.execute(
                    "UPDATE memories SET content=?,updated_at=? WHERE id=? AND owner=?",
                    (event[1], int(time.time()), row[0], owner))
            self._db.execute("UPDATE automatic_memory_log SET undone=1 WHERE id=? AND owner=?", (event_id, owner))
            return True

    def delete_memory(self, memory_id: str, owner: str = "admin") -> bool:
        with self._lock:
            cursor = self._db.execute("DELETE FROM memories WHERE id=? AND owner=?", (memory_id, owner))
            self._db.commit()
            return cursor.rowcount > 0

    # --- Daily turn quota -------------------------------------------------

    @staticmethod
    def _utc_day() -> str:
        return time.strftime("%Y-%m-%d", time.gmtime())

    @staticmethod
    def _utc_reset_at() -> str:
        now = datetime.now(timezone.utc)
        reset = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        return reset.isoformat()

    def consume_turn(self, owner: str, limit: int = 0) -> dict:
        """Atomically reserve one model turn for today's UTC date.

        A limit of 0 means unlimited. The reservation happens before any
        provider call so concurrent requests cannot exceed the cap.
        """
        day = self._utc_day()
        with self._lock, self._db:
            self._db.execute("BEGIN IMMEDIATE")
            row = self._db.execute(
                "SELECT turns FROM usage_daily WHERE owner=? AND day=?", (owner, day)
            ).fetchone()
            used = row[0] if row else 0
            if limit > 0 and used >= limit:
                return {"allowed": False, "used": used, "limit": limit,
                        "remaining": 0, "day": day, "reset_at": self._utc_reset_at()}
            used += 1
            self._db.execute(
                "INSERT INTO usage_daily(owner,day,turns) VALUES(?,?,?) "
                "ON CONFLICT(owner,day) DO UPDATE SET turns=excluded.turns",
                (owner, day, used))
        return {"allowed": True, "used": used, "limit": limit,
                "remaining": max(0, limit - used) if limit > 0 else None,
                "day": day, "reset_at": self._utc_reset_at()}

    def usage_today(self, owner: str, limit: int = 0) -> dict:
        day = self._utc_day()
        with self._lock:
            row = self._db.execute(
                "SELECT turns FROM usage_daily WHERE owner=? AND day=?", (owner, day)
            ).fetchone()
        used = row[0] if row else 0
        return {"used": used, "limit": limit,
                "remaining": max(0, limit - used) if limit > 0 else None,
                "day": day, "reset_at": self._utc_reset_at()}

    # --- Minimal audit trail ---------------------------------------------

    def audit(self, owner: str, action: str, detail: str = "") -> None:
        """Record an action name only; never message text or credentials."""
        try:
            with self._lock:
                self._db.execute(
                    "INSERT INTO audit_log(owner,action,detail,created_at) VALUES(?,?,?,?)",
                    (str(owner)[:64], str(action)[:40], str(detail)[:160], int(time.time())))
                self._db.execute(
                    "DELETE FROM audit_log WHERE id NOT IN "
                    "(SELECT id FROM audit_log ORDER BY id DESC LIMIT 5000)")
                self._db.commit()
        except sqlite3.Error:
            # Auditing must never break the user-facing operation.
            self._db.rollback()

    def list_audit(self, limit: int = 50, owner: str | None = None) -> list[dict]:
        limit = max(1, min(int(limit), 200))
        with self._lock:
            if owner is None:
                rows = self._db.execute(
                    "SELECT owner,action,detail,created_at FROM audit_log "
                    "ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
            else:
                rows = self._db.execute(
                    "SELECT owner,action,detail,created_at FROM audit_log "
                    "WHERE owner=? ORDER BY id DESC LIMIT ?", (owner, limit)).fetchall()
        return [{"owner": r[0], "action": r[1], "detail": r[2], "created_at": r[3]}
                for r in rows]

    # --- Read-only share links -------------------------------------------

    def create_share(self, conversation_id: str, owner: str, days: int = 7,
                     message_index: int | None = None) -> dict | None:
        if type(days) is not int or not 1 <= days <= 30:
            raise ValueError("invalid_share_days")
        if message_index is not None and (type(message_index) is not int or message_index < 0):
            raise ValueError("invalid_message_index")
        if not self.exists(conversation_id, owner):
            return None
        token = secrets.token_urlsafe(24)
        now = int(time.time())
        expires_at = now + days * 86400
        with self._lock:
            self._db.execute(
                "INSERT INTO conversation_shares(token,conversation_id,owner,created_at,expires_at,message_index) "
                "VALUES(?,?,?,?,?,?)", (token, conversation_id, owner, now, expires_at, message_index))
            self._db.commit()
        return {"token": token, "created_at": now, "expires_at": expires_at,
                "days": days, "message_index": message_index}

    def active_shares(self, conversation_id: str, owner: str) -> list[dict]:
        now = int(time.time())
        with self._lock:
            rows = self._db.execute(
                "SELECT token,created_at,expires_at,message_index FROM conversation_shares "
                "WHERE conversation_id=? AND owner=? AND revoked=0 AND expires_at>? "
                "ORDER BY created_at DESC", (conversation_id, owner, now)).fetchall()
        return [{"token": r[0], "created_at": r[1], "expires_at": r[2],
                 "message_index": r[3]} for r in rows]

    def get_share(self, token: str) -> dict | None:
        now = int(time.time())
        with self._lock:
            row = self._db.execute(
                "SELECT conversation_id,owner,expires_at,message_index FROM conversation_shares "
                "WHERE token=? AND revoked=0 AND expires_at>?", (token, now)).fetchone()
        return {"conversation_id": row[0], "owner": row[1], "expires_at": row[2],
                "message_index": row[3]} if row else None

    def revoke_share(self, token: str, owner: str) -> bool:
        with self._lock:
            cursor = self._db.execute(
                "UPDATE conversation_shares SET revoked=1 WHERE token=? AND owner=?",
                (token, owner))
            self._db.commit()
            return cursor.rowcount > 0

    # --- Quick notes, reminders, templates and project instructions -------

    def list_notes(self, owner: str = "admin") -> list[dict]:
        with self._lock:
            rows = self._db.execute(
                "SELECT id,content,created_at,updated_at FROM quick_notes "
                "WHERE owner=? ORDER BY updated_at DESC, rowid DESC", (owner,)).fetchall()
        return [{"id": r[0], "content": r[1], "created_at": r[2], "updated_at": r[3]}
                for r in rows]

    def save_note(self, note_id: str, content: str, owner: str = "admin") -> dict:
        """Create or update one owner-scoped note; never touches another owner's."""
        now = int(time.time())
        with self._lock, self._db:
            self._db.execute("BEGIN IMMEDIATE")
            row = self._db.execute(
                "SELECT 1 FROM quick_notes WHERE id=? AND owner=?", (note_id, owner)).fetchone()
            if row is None:
                self._db.execute(
                    "INSERT INTO quick_notes(id,owner,content,created_at,updated_at) VALUES(?,?,?,?,?)",
                    (note_id, owner, content, now, now))
            else:
                self._db.execute(
                    "UPDATE quick_notes SET content=?,updated_at=? WHERE id=? AND owner=?",
                    (content, now, note_id, owner))
        return {"id": note_id, "content": content, "updated_at": now}

    def delete_note(self, note_id: str, owner: str = "admin") -> bool:
        with self._lock:
            cursor = self._db.execute(
                "DELETE FROM quick_notes WHERE id=? AND owner=?", (note_id, owner))
            self._db.commit()
            return cursor.rowcount > 0

    def list_reminders(self, owner: str = "admin", include_done: bool = True) -> list[dict]:
        query = "SELECT id,content,due,done,created_at FROM reminders WHERE owner=?"
        if not include_done:
            query += " AND done=0"
        # Pending first, dated before undated, earliest due date first.
        query += (" ORDER BY done ASC, CASE WHEN due='' THEN 1 ELSE 0 END ASC, "
                  "due ASC, created_at DESC")
        with self._lock:
            rows = self._db.execute(query, (owner,)).fetchall()
        return [{"id": r[0], "content": r[1], "due": r[2], "done": bool(r[3]),
                 "created_at": r[4]} for r in rows]

    def save_reminder(self, reminder_id: str, content: str, due: str = "",
                      owner: str = "admin") -> dict:
        """Upsert text and date only; completion stays an explicit action."""
        with self._lock, self._db:
            self._db.execute("BEGIN IMMEDIATE")
            row = self._db.execute(
                "SELECT 1 FROM reminders WHERE id=? AND owner=?", (reminder_id, owner)).fetchone()
            if row is None:
                self._db.execute(
                    "INSERT INTO reminders(id,owner,content,due,done,created_at) VALUES(?,?,?,?,0,?)",
                    (reminder_id, owner, content, due, int(time.time())))
            else:
                self._db.execute(
                    "UPDATE reminders SET content=?,due=? WHERE id=? AND owner=?",
                    (content, due, reminder_id, owner))
        return {"id": reminder_id, "content": content, "due": due}

    def set_reminder_done(self, reminder_id: str, value: bool, owner: str = "admin") -> bool:
        with self._lock:
            cursor = self._db.execute(
                "UPDATE reminders SET done=? WHERE id=? AND owner=?",
                (int(bool(value)), reminder_id, owner))
            self._db.commit()
            return cursor.rowcount > 0

    def delete_reminder(self, reminder_id: str, owner: str = "admin") -> bool:
        with self._lock:
            cursor = self._db.execute(
                "DELETE FROM reminders WHERE id=? AND owner=?", (reminder_id, owner))
            self._db.commit()
            return cursor.rowcount > 0

    def list_templates(self, owner: str = "admin") -> list[dict]:
        with self._lock:
            rows = self._db.execute(
                "SELECT id,title,body,created_at FROM prompt_templates "
                "WHERE owner=? ORDER BY created_at DESC, rowid DESC", (owner,)).fetchall()
        return [{"id": r[0], "title": r[1], "body": r[2], "created_at": r[3]}
                for r in rows]

    def save_template(self, template_id: str, title: str, body: str,
                      owner: str = "admin") -> dict:
        with self._lock:
            self._db.execute(
                "INSERT INTO prompt_templates(id,owner,title,body,created_at) VALUES(?,?,?,?,?) "
                "ON CONFLICT(id) DO UPDATE SET title=excluded.title, body=excluded.body "
                "WHERE prompt_templates.owner=excluded.owner",
                (template_id, owner, title, body, int(time.time())))
            self._db.commit()
        return {"id": template_id, "title": title, "body": body}

    def delete_template(self, template_id: str, owner: str = "admin") -> bool:
        with self._lock:
            cursor = self._db.execute(
                "DELETE FROM prompt_templates WHERE id=? AND owner=?", (template_id, owner))
            self._db.commit()
            return cursor.rowcount > 0

    def project_instructions(self, owner: str = "admin", project: str = "") -> str:
        with self._lock:
            row = self._db.execute(
                "SELECT instructions FROM project_instructions WHERE owner=? AND project=?",
                (owner, project)).fetchone()
        return row[0] if row else ""

    def set_project_instructions(self, owner: str, project: str, instructions: str) -> None:
        """Empty text deletes the row, so "General" can go back to having none."""
        with self._lock, self._db:
            self._db.execute("BEGIN IMMEDIATE")
            if instructions.strip():
                self._db.execute(
                    "INSERT INTO project_instructions(owner,project,instructions,updated_at) "
                    "VALUES(?,?,?,?) ON CONFLICT(owner,project) DO UPDATE SET "
                    "instructions=excluded.instructions, updated_at=excluded.updated_at",
                    (owner, project, instructions, int(time.time())))
            else:
                self._db.execute(
                    "DELETE FROM project_instructions WHERE owner=? AND project=?",
                    (owner, project))

    # --- Aggregate metrics ------------------------------------------------

    def metrics_counts(self) -> dict[str, int]:
        """Counts only: never message text, identities or URLs."""
        with self._lock:
            def count(query: str, params: tuple = ()) -> int:
                return int(self._db.execute(query, params).fetchone()[0])
            return {
                "conversations": count("SELECT COUNT(*) FROM conversations"),
                "users_enabled": count("SELECT COUNT(*) FROM users WHERE enabled=1"),
                "memories": count("SELECT COUNT(*) FROM memories"),
                "quick_notes": count("SELECT COUNT(*) FROM quick_notes"),
                "reminders_pending": count("SELECT COUNT(*) FROM reminders WHERE done=0"),
                "prompt_templates": count("SELECT COUNT(*) FROM prompt_templates"),
                "active_shares": count(
                    "SELECT COUNT(*) FROM conversation_shares WHERE revoked=0 AND expires_at>?",
                    (int(time.time()),)),
            }

    def conversation_title(self, conversation_id: str, owner: str = "admin") -> str:
        with self._lock:
            row = self._db.execute(
                "SELECT title FROM conversation_index WHERE id=? AND owner=?",
                (conversation_id, owner)).fetchone()
        return row[0] if row else "Conversación"

    # --- Account deletion -------------------------------------------------

    def is_oidc_user(self, username: str) -> bool:
        with self._lock:
            row = self._db.execute(
                "SELECT 1 FROM oidc_identities WHERE username=? LIMIT 1", (username,)).fetchone()
        return row is not None

    def delete_account(self, username: str) -> bool:
        """Delete every owner-scoped row and the account, in one transaction.

        Refuses to remove the last enabled administrator so the installation
        cannot be left without an operator.
        """
        with self._lock, self._db:
            self._db.execute("BEGIN IMMEDIATE")
            row = self._db.execute(
                "SELECT admin FROM users WHERE username=?", (username,)).fetchone()
            if row is None:
                return False
            if row[0]:
                admins = self._db.execute(
                    "SELECT COUNT(*) FROM users WHERE admin=1 AND enabled=1").fetchone()[0]
                if admins <= 1:
                    raise ValueError("last_admin")
            for table, column in (
                ("conversations", "owner"),
                ("conversation_index", "owner"),
                ("memories", "owner"),
                ("automatic_memory_log", "owner"),
                ("image_attachments", "owner"),
                ("conversation_documents", "owner"),
                ("conversation_summary_versions", "owner"),
                ("conversation_summary_state", "owner"),
                ("usage_daily", "owner"),
                ("conversation_shares", "owner"),
                ("quick_notes", "owner"),
                ("reminders", "owner"),
                ("prompt_templates", "owner"),
                ("project_instructions", "owner"),
                ("audit_log", "owner"),
                ("oidc_identities", "username"),
            ):
                self._db.execute(f"DELETE FROM {table} WHERE {column}=?", (username,))
            self._db.execute("DELETE FROM users WHERE username=?", (username,))
            return True
