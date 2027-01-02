"""SQLite memory: memories, reminders, audit log.

Passwords/API keys/tokens are refused, never stored.
"""
from __future__ import annotations

import json
import re
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path


class SecretRefusedError(ValueError):
    pass


class MemoryDisabledError(RuntimeError):
    pass


# Strong secret-shaped tokens. gsk_ is Basit's own Groq key format —
# it MUST be covered everywhere (v0.14.2: it was missing here while
# providers.py already sanitized it, so a key pasted into chat would
# have persisted in conversation history/title and been sent to the
# LLM as context).
_TOKEN_PATTERNS = [
    re.compile(r"\bgsk_[A-Za-z0-9]{16,}\b"),
    re.compile(r"\bxai-[A-Za-z0-9]{16,}\b"),
    re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_\-]{16,}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bAIza[A-Za-z0-9_\-]{20,}\b"),
    re.compile(r"\bAKIA[A-Z0-9]{16}\b"),
    re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}"
               r"\.[A-Za-z0-9_\-]{10,}\b"),
    re.compile(r"\bBearer\s+[A-Za-z0-9._\-]{8,}", re.I),
    re.compile(r"-----BEGIN (?:RSA |EC )?PRIVATE KEY-----"),
]

# Labelled secrets in English AND Roman Urdu phrasing:
# "password is X", "mera password ye hai X", "api key ye wali hai: X",
# "mera password X hai". A value is required, and common non-secret
# follow-ups are excluded so "password manager kholo", "mera password
# change karna hai" and "mera password kya hai" stay normal commands.
_NOT_A_VALUE = (r"(?!change\b|reset\b|bhool\b|forgot\b|kya\b|manager\b|"
                r"hai\b|is\b|kahan\b|kaise\b|chahiye\b|lagao\b|"
                r"set\b|wala\b|wali\b|ye\b|yeh\b)")
_LABEL = (r"(?:password|passwd|pwd|api[\s_-]?key|secret|token|"
          r"private[\s_-]?key|otp|pin code)")
_LABELLED_PATTERNS = [
    # "password hai X" / "api key ye wali hai: X" (value 4+ chars)
    re.compile(r"\b" + _LABEL +
               r"\b\s*(?:ye|yeh)?\s*(?:wali|wala)?\s*(?:hai|is)\s*[:=]?\s*"
               + _NOT_A_VALUE + r"\S{4,}", re.I),
    # "token = xyz" / "password: abc" (explicit separator, any value)
    re.compile(r"\b" + _LABEL + r"\b\s*[:=]\s*" + _NOT_A_VALUE +
               r"\S+", re.I),
    # "mera password X hai"
    re.compile(r"\b" + _LABEL + r"\b\s+" + _NOT_A_VALUE +
               r"\S{4,}\s+(?:hai|hy)\b", re.I),
]

_SECRET_PATTERNS = _LABELLED_PATTERNS + _TOKEN_PATTERNS
_REDACT_PATTERNS = _LABELLED_PATTERNS + _TOKEN_PATTERNS


def contains_secret(text) -> bool:
    """True if text carries a secret-shaped token or a labelled
    secret value. Mere mention of the word password/key is not a
    secret ("password manager kholo" returns False)."""
    if not isinstance(text, str) or not text:
        return False
    return any(p.search(text) for p in _SECRET_PATTERNS)


def redact_secrets(text):
    """Replace secret-shaped values before storage/export/logging."""
    if not isinstance(text, str):
        return text
    redacted = text
    for pattern in _REDACT_PATTERNS:
        redacted = pattern.sub("[REDACTED]", redacted)
    return redacted


def _redact_deep(value):
    if isinstance(value, str):
        return redact_secrets(value)
    if isinstance(value, dict):
        return {k: _redact_deep(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_redact_deep(v) for v in value]
    return value


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _locked(fn):
    """Serialize SQLite access: the brain server is multi-threaded."""
    def wrapper(self, *args, **kwargs):
        with self._lock:
            return fn(self, *args, **kwargs)
    return wrapper


class MemoryStore:
    def __init__(self, db_path):
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            Path(self.db_path).expanduser().parent.mkdir(parents=True,
                                                         exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        try:
            self._init_schema()
        except BaseException:
            # v0.14.9 (monitor P0b): close before re-raising. An
            # open handle blocks renaming a corrupt database
            # aside on Windows (sharing violation), which broke
            # open_store recovery — and the Windows Actions
            # build — while Linux silently allowed the rename.
            try:
                self._conn.close()
            except Exception:
                pass
            raise

    def _init_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT NOT NULL DEFAULT 'general',
                content TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS reminders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                text TEXT NOT NULL,
                due_at TEXT,
                created_at TEXT NOT NULL,
                done INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS conversations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL DEFAULT '',
                language TEXT NOT NULL DEFAULT 'english',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id INTEGER NOT NULL
                    REFERENCES conversations(id),
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                language TEXT NOT NULL DEFAULT 'english',
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_messages_conversation
                ON messages(conversation_id, id);
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                description TEXT NOT NULL DEFAULT '',
                intent TEXT NOT NULL DEFAULT '',
                language TEXT NOT NULL DEFAULT 'english',
                status TEXT NOT NULL DEFAULT 'pending',
                current_step INTEGER NOT NULL DEFAULT 0,
                summary TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS task_steps (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL REFERENCES tasks(id),
                idx INTEGER NOT NULL,
                tool TEXT NOT NULL,
                args_json TEXT NOT NULL DEFAULT '{}',
                description TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'pending',
                result_json TEXT NOT NULL DEFAULT '{}',
                operation_id TEXT NOT NULL UNIQUE,
                attempts INTEGER NOT NULL DEFAULT 0,
                UNIQUE(task_id, idx)
            );
            CREATE TABLE IF NOT EXISTS operations (
                operation_id TEXT PRIMARY KEY,
                task_id INTEGER NOT NULL,
                step_idx INTEGER NOT NULL,
                tool TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'started',
                result_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                completed_at TEXT
            );
            CREATE TABLE IF NOT EXISTS undo_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                operation TEXT NOT NULL,
                payload_json TEXT NOT NULL DEFAULT '{}',
                status TEXT NOT NULL DEFAULT 'active',
                created_at TEXT NOT NULL,
                undone_at TEXT
            );
            CREATE TABLE IF NOT EXISTS preferences (
                key TEXT PRIMARY KEY,
                value_json TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS projects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                path TEXT NOT NULL DEFAULT '',
                stack TEXT NOT NULL DEFAULT '',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS frequent_apps (
                app TEXT PRIMARY KEY,
                uses INTEGER NOT NULL DEFAULT 0,
                last_used_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tool_name TEXT NOT NULL,
                status TEXT NOT NULL,
                detail TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );
            """)
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    # -- memories ---------------------------------------------------------
    @staticmethod
    def check_secret(content: str) -> None:
        for pattern in _SECRET_PATTERNS:
            if pattern.search(content or ""):
                raise SecretRefusedError(
                    "Refused: passwords, API keys and tokens are never "
                    "stored in RIZSHAH memory.")

    @_locked
    def save_memory(self, content: str, category: str = "general") -> int:
        if not self.memory_enabled():
            raise MemoryDisabledError(
                "Memory is disabled by the user; nothing was stored.")
        content = (content or "").strip()
        if not content:
            raise ValueError("Memory content is empty.")
        self.check_secret(content)
        cur = self._conn.execute(
            "INSERT INTO memories (category, content, created_at, updated_at)"
            " VALUES (?, ?, ?, ?)", (category, content, _now(), _now()))
        self._conn.commit()
        return int(cur.lastrowid)

    @_locked
    def search_memories(self, query: str = "") -> list[dict]:
        if query:
            rows = self._conn.execute(
                "SELECT * FROM memories WHERE content LIKE ?"
                " ORDER BY id DESC", (f"%{query}%",)).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM memories ORDER BY id DESC").fetchall()
        return [dict(r) for r in rows]

    @_locked
    def delete_memory(self, memory_id: int) -> bool:
        cur = self._conn.execute("DELETE FROM memories WHERE id = ?",
                                 (int(memory_id),))
        self._conn.commit()
        return cur.rowcount > 0

    # -- reminders --------------------------------------------------------
    @_locked
    def create_reminder(self, text: str, due_at: str | None = None) -> int:
        text = (text or "").strip()
        if not text:
            raise ValueError("Reminder text is empty.")
        cur = self._conn.execute(
            "INSERT INTO reminders (text, due_at, created_at)"
            " VALUES (?, ?, ?)", (redact_secrets(text), due_at, _now()))
        self._conn.commit()
        return int(cur.lastrowid)

    @_locked
    def list_reminders(self, include_done: bool = False) -> list[dict]:
        sql = "SELECT * FROM reminders"
        if not include_done:
            sql += " WHERE done = 0"
        sql += " ORDER BY id DESC"
        return [dict(r) for r in self._conn.execute(sql).fetchall()]

    # -- conversations (Phase 2) -------------------------------------------
    @_locked
    def create_conversation(self, title: str = "",
                            language: str = "english") -> int:
        cur = self._conn.execute(
            "INSERT INTO conversations (title, language, created_at,"
            " updated_at) VALUES (?, ?, ?, ?)",
            (redact_secrets(title or "")[:120], language, _now(), _now()))
        self._conn.commit()
        return int(cur.lastrowid)

    @_locked
    def conversation_exists(self, conversation_id: int) -> bool:
        row = self._conn.execute(
            "SELECT 1 FROM conversations WHERE id = ?",
            (int(conversation_id),)).fetchone()
        return row is not None

    @_locked
    def add_message(self, conversation_id: int, role: str, content: str,
                    language: str = "english") -> int:
        if role not in ("user", "assistant", "system", "tool"):
            raise ValueError(f"Unknown message role: {role}")
        cur = self._conn.execute(
            "INSERT INTO messages (conversation_id, role, content,"
            " language, created_at) VALUES (?, ?, ?, ?, ?)",
            (int(conversation_id), role, redact_secrets(content), language, _now()))
        self._conn.execute(
            "UPDATE conversations SET updated_at = ? WHERE id = ?",
            (_now(), int(conversation_id)))
        self._conn.commit()
        return int(cur.lastrowid)

    @_locked
    def get_history(self, conversation_id: int,
                    limit: int = 20) -> list[dict]:
        """Last *limit* messages, oldest first (context retrieval)."""
        rows = self._conn.execute(
            "SELECT * FROM messages WHERE conversation_id = ?"
            " ORDER BY id DESC LIMIT ?",
            (int(conversation_id), int(limit))).fetchall()
        out = []
        for r in reversed(rows):
            d = dict(r)
            d["content"] = redact_secrets(d.get("content", ""))
            out.append(d)
        return out

    @_locked
    def list_conversations(self, limit: int = 20) -> list[dict]:
        rows = self._conn.execute(
            "SELECT * FROM conversations ORDER BY updated_at DESC, id DESC"
            " LIMIT ?", (int(limit),)).fetchall()
        return [dict(r) for r in rows]

    # -- tasks (Phase 3) ----------------------------------------------------
    @_locked
    def create_task(self, description: str, intent: str,
                    language: str = "english") -> int:
        cur = self._conn.execute(
            "INSERT INTO tasks (description, intent, language, status,"
            " created_at, updated_at) VALUES (?, ?, ?, 'pending', ?, ?)",
            (redact_secrets(description or ""), intent, language, _now(), _now()))
        self._conn.commit()
        return int(cur.lastrowid)

    @_locked
    def get_task(self, task_id: int) -> dict | None:
        row = self._conn.execute("SELECT * FROM tasks WHERE id = ?",
                                 (int(task_id),)).fetchone()
        return dict(row) if row else None

    @_locked
    def update_task(self, task_id: int, status: str | None = None,
                    current_step: int | None = None,
                    summary: str | None = None) -> None:
        task = self.get_task(task_id)
        if task is None:
            raise ValueError(f"Task {task_id} does not exist.")
        self._conn.execute(
            "UPDATE tasks SET status = ?, current_step = ?, summary = ?,"
            " updated_at = ? WHERE id = ?",
            (status if status is not None else task["status"],
             current_step if current_step is not None
             else task["current_step"],
             redact_secrets(summary) if summary is not None else task["summary"],
             _now(), int(task_id)))
        self._conn.commit()

    @_locked
    def list_tasks(self, limit: int = 20) -> list[dict]:
        rows = self._conn.execute(
            "SELECT * FROM tasks ORDER BY id DESC LIMIT ?",
            (int(limit),)).fetchall()
        return [dict(r) for r in rows]

    @_locked
    def add_task_step(self, task_id: int, idx: int, tool: str,
                      args: dict, description: str,
                      operation_id: str) -> int:
        cur = self._conn.execute(
            "INSERT INTO task_steps (task_id, idx, tool, args_json,"
            " description, operation_id) VALUES (?, ?, ?, ?, ?, ?)",
            (int(task_id), int(idx), tool, json.dumps(_redact_deep(args)), redact_secrets(description or ""),
             operation_id))
        self._conn.commit()
        return int(cur.lastrowid)

    @_locked
    def get_task_steps(self, task_id: int) -> list[dict]:
        rows = self._conn.execute(
            "SELECT * FROM task_steps WHERE task_id = ? ORDER BY idx",
            (int(task_id),)).fetchall()
        steps = []
        for row in rows:
            step = dict(row)
            step["args"] = json.loads(step.pop("args_json") or "{}")
            step["result"] = json.loads(step.pop("result_json") or "{}")
            steps.append(step)
        return steps

    @_locked
    def update_task_step(self, task_id: int, idx: int, status: str,
                         result: dict | None = None,
                         attempts: int | None = None) -> None:
        steps = self.get_task_steps(task_id)
        current = next((s for s in steps if s["idx"] == idx), None)
        if current is None:
            raise ValueError(f"Task {task_id} has no step {idx}.")
        self._conn.execute(
            "UPDATE task_steps SET status = ?, result_json = ?,"
            " attempts = ? WHERE task_id = ? AND idx = ?",
            (status,
             json.dumps(result if result is not None else current["result"]),
             attempts if attempts is not None else current["attempts"],
             int(task_id), int(idx)))
        self._conn.commit()

    @_locked
    def get_operation(self, operation_id: str) -> dict | None:
        row = self._conn.execute(
            "SELECT * FROM operations WHERE operation_id = ?",
            (operation_id,)).fetchone()
        if not row:
            return None
        op = dict(row)
        op["result"] = json.loads(op.pop("result_json") or "{}")
        return op

    @_locked
    def start_operation(self, operation_id: str, task_id: int,
                        step_idx: int, tool: str) -> dict:
        """Insert-or-return-existing: the duplicate-execution guard."""
        self._conn.execute(
            "INSERT OR IGNORE INTO operations (operation_id, task_id,"
            " step_idx, tool, status, created_at)"
            " VALUES (?, ?, ?, ?, 'started', ?)",
            (operation_id, int(task_id), int(step_idx), tool, _now()))
        self._conn.commit()
        return self.get_operation(operation_id)

    @_locked
    def complete_operation(self, operation_id: str, status: str,
                           result: dict) -> None:
        self._conn.execute(
            "UPDATE operations SET status = ?, result_json = ?,"
            " completed_at = ? WHERE operation_id = ?",
            (status, json.dumps(result), _now(), operation_id))
        self._conn.commit()

    # -- undo log (Phase 4) ---------------------------------------------------
    @_locked
    def log_undo(self, operation: str, payload: dict) -> int:
        cur = self._conn.execute(
            "INSERT INTO undo_log (operation, payload_json, created_at)"
            " VALUES (?, ?, ?)",
            (operation, json.dumps(payload), _now()))
        self._conn.commit()
        return int(cur.lastrowid)

    @_locked
    def latest_undo(self) -> dict | None:
        row = self._conn.execute(
            "SELECT * FROM undo_log WHERE status = 'active'"
            " ORDER BY id DESC LIMIT 1").fetchone()
        if not row:
            return None
        entry = dict(row)
        entry["payload"] = json.loads(entry.pop("payload_json") or "{}")
        return entry

    @_locked
    def mark_undone(self, undo_id: int) -> None:
        self._conn.execute(
            "UPDATE undo_log SET status = 'undone', undone_at = ?"
            " WHERE id = ?", (_now(), int(undo_id)))
        self._conn.commit()

    @_locked
    def list_undo(self, limit: int = 20) -> list[dict]:
        rows = self._conn.execute(
            "SELECT * FROM undo_log ORDER BY id DESC LIMIT ?",
            (int(limit),)).fetchall()
        entries = []
        for row in rows:
            entry = dict(row)
            entry["payload"] = json.loads(entry.pop("payload_json") or "{}")
            entries.append(entry)
        return entries

    # -- preferences / projects / control (Phase 7) -------------------------
    @_locked
    def set_preference(self, key: str, value) -> None:
        self.check_secret(f"{key}={value}")
        self._conn.execute(
            "INSERT INTO preferences (key, value_json, updated_at)"
            " VALUES (?, ?, ?)"
            " ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json,"
            " updated_at = excluded.updated_at",
            (key, json.dumps(value), _now()))
        self._conn.commit()

    @_locked
    def get_preference(self, key: str, default=None):
        row = self._conn.execute(
            "SELECT value_json FROM preferences WHERE key = ?",
            (key,)).fetchone()
        return json.loads(row["value_json"]) if row else default

    @_locked
    def list_preferences(self) -> dict:
        return {r["key"]: json.loads(r["value_json"])
                for r in self._conn.execute(
                    "SELECT * FROM preferences ORDER BY key").fetchall()}

    # Structured preference helpers (language, voice, folders, apps).
    def set_language_preference(self, language: str) -> None:
        if language not in ("roman_urdu", "english", "auto"):
            raise ValueError(f"Unknown language preference: {language}")
        self.set_preference("language", language)

    def set_voice_speed(self, speed: float) -> None:
        speed = float(speed)
        if not (0.5 <= speed <= 2.0):
            raise ValueError("Voice speed must be between 0.5 and 2.0.")
        self.set_preference("voice_speed", speed)

    def set_approved_folders(self, folders) -> None:
        cleaned = [str(Path(f).expanduser()) for f in folders if str(f).strip()]
        if not cleaned:
            raise ValueError("At least one approved folder is required.")
        self.set_preference("approved_folders", cleaned)

    def approved_folders(self) -> list:
        return list(self.get_preference("approved_folders", []) or [])

    @_locked
    def record_app_use(self, app: str) -> int:
        app = (app or "").strip().lower()
        if not app:
            raise ValueError("App name is empty.")
        self._conn.execute(
            "INSERT INTO frequent_apps (app, uses, last_used_at)"
            " VALUES (?, 1, ?)"
            " ON CONFLICT(app) DO UPDATE SET uses = uses + 1,"
            " last_used_at = excluded.last_used_at", (app, _now()))
        self._conn.commit()
        row = self._conn.execute(
            "SELECT uses FROM frequent_apps WHERE app = ?",
            (app,)).fetchone()
        return int(row["uses"])

    @_locked
    def frequent_apps(self, limit: int = 10) -> list[dict]:
        return [dict(r) for r in self._conn.execute(
            "SELECT * FROM frequent_apps ORDER BY uses DESC, app"
            " LIMIT ?", (int(limit),)).fetchall()]

    @_locked
    def add_project(self, name: str, path: str = "", stack: str = "",
                    notes: str = "") -> int:
        name = (name or "").strip()
        if not name:
            raise ValueError("Project name is empty.")
        self.check_secret(f"{name} {path} {stack} {notes}")
        self._conn.execute(
            "INSERT INTO projects (name, path, stack, notes, created_at,"
            " updated_at) VALUES (?, ?, ?, ?, ?, ?)"
            " ON CONFLICT(name) DO UPDATE SET path = excluded.path,"
            " stack = excluded.stack, notes = excluded.notes,"
            " updated_at = excluded.updated_at",
            (name, path, stack, notes, _now(), _now()))
        self._conn.commit()
        row = self._conn.execute(
            "SELECT id FROM projects WHERE name = ?", (name,)).fetchone()
        return int(row["id"])

    @_locked
    def list_projects(self) -> list[dict]:
        return [dict(r) for r in self._conn.execute(
            "SELECT * FROM projects ORDER BY name").fetchall()]

    @_locked
    def get_project(self, name: str) -> dict | None:
        row = self._conn.execute(
            "SELECT * FROM projects WHERE lower(name) = lower(?)",
            ((name or "").strip(),)).fetchone()
        return dict(row) if row else None

    @_locked
    def delete_project(self, name: str) -> bool:
        cur = self._conn.execute(
            "DELETE FROM projects WHERE lower(name) = lower(?)",
            ((name or "").strip(),))
        self._conn.commit()
        return cur.rowcount > 0

    # Memory on/off switch: user control, persisted as a preference.
    def set_memory_enabled(self, enabled: bool) -> None:
        self.set_preference("memory_enabled", bool(enabled))

    def memory_enabled(self) -> bool:
        return bool(self.get_preference("memory_enabled", True))

    @_locked
    def all_messages(self, limit: int = 1000) -> list[dict]:
        return [dict(r) for r in self._conn.execute(
            "SELECT * FROM messages ORDER BY id LIMIT ?",
            (int(limit),)).fetchall()]

    @_locked
    def export_memory(self) -> dict:
        """Full user-owned export. Secret-shaped values are redacted
        on the way out as defence-in-depth (they are also refused /
        redacted on every write path)."""
        return _redact_deep({
            "exported_at": _now(),
            "memory_enabled": self.memory_enabled(),
            "preferences": self.list_preferences(),
            "memories": self.search_memories(""),
            "projects": self.list_projects(),
            "frequent_apps": self.frequent_apps(limit=100),
            "reminders": self.list_reminders(include_done=True),
            "conversations": self.list_conversations(limit=100),
            "messages": self.all_messages(),
        })

    @_locked
    def delete_all_memories(self) -> int:
        cur = self._conn.execute("DELETE FROM memories")
        self._conn.commit()
        return int(cur.rowcount)

    # -- audit ------------------------------------------------------------
    @_locked
    def log_audit(self, tool_name: str, status: str, detail: str = "") -> int:
        cur = self._conn.execute(
            "INSERT INTO audit_log (tool_name, status, detail, created_at)"
            " VALUES (?, ?, ?, ?)",
            (tool_name, status, redact_secrets(detail)[:500], _now()))
        self._conn.commit()
        return int(cur.lastrowid)

    @_locked
    def list_audit(self, limit: int = 50) -> list[dict]:
        rows = self._conn.execute(
            "SELECT * FROM audit_log ORDER BY id DESC LIMIT ?",
            (int(limit),)).fetchall()
        return [dict(r) for r in rows]
