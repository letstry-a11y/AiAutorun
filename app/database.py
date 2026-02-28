"""SQLite database operations for AiAutorun."""

import sqlite3
from typing import Optional

from .config import DB_PATH
from .models import Task

_CREATE_SETTINGS_TABLE = """
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT
);
"""

_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS tasks (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    title         TEXT    NOT NULL,
    prompt        TEXT    NOT NULL,
    status        TEXT    NOT NULL DEFAULT 'pending'
                  CHECK (status IN ('pending','running','done','failed','cancelled')),
    priority      INTEGER NOT NULL DEFAULT 0,
    max_iterations INTEGER NOT NULL DEFAULT 1,
    result        TEXT,
    cost_usd      REAL,
    input_tokens  INTEGER,
    output_tokens INTEGER,
    num_turns     INTEGER,
    duration_ms   INTEGER,
    error         TEXT,
    created_at    TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    started_at    TEXT,
    completed_at  TEXT
);
"""


class Database:
    """Singleton SQLite database wrapper."""

    _instance: Optional["Database"] = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._conn = None
        return cls._instance

    def connect(self):
        if self._conn is None:
            self._conn = sqlite3.connect(DB_PATH)
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("PRAGMA journal_mode=WAL;")
            self._conn.execute(_CREATE_SETTINGS_TABLE)
            self._conn.execute(_CREATE_TABLE)
            self._conn.commit()
            # Migration: add max_iterations to existing databases
            try:
                self._conn.execute(
                    "ALTER TABLE tasks ADD COLUMN max_iterations INTEGER NOT NULL DEFAULT 1"
                )
                self._conn.commit()
            except sqlite3.OperationalError:
                pass  # column already exists

    @property
    def conn(self) -> sqlite3.Connection:
        if self._conn is None:
            self.connect()
        return self._conn

    def _row_to_task(self, row: sqlite3.Row) -> Task:
        return Task(
            id=row["id"],
            title=row["title"],
            prompt=row["prompt"],
            status=row["status"],
            priority=row["priority"],
            max_iterations=row["max_iterations"],
            result=row["result"],
            cost_usd=row["cost_usd"],
            input_tokens=row["input_tokens"],
            output_tokens=row["output_tokens"],
            num_turns=row["num_turns"],
            duration_ms=row["duration_ms"],
            error=row["error"],
            created_at=row["created_at"],
            started_at=row["started_at"],
            completed_at=row["completed_at"],
        )

    def get_all_tasks(self) -> list[Task]:
        rows = self.conn.execute(
            "SELECT * FROM tasks ORDER BY priority DESC, id ASC"
        ).fetchall()
        return [self._row_to_task(r) for r in rows]

    def get_task(self, task_id: int) -> Optional[Task]:
        row = self.conn.execute(
            "SELECT * FROM tasks WHERE id = ?", (task_id,)
        ).fetchone()
        return self._row_to_task(row) if row else None

    def add_task(self, title: str, prompt: str, priority: int = 0,
                 max_iterations: int = 1) -> int:
        cur = self.conn.execute(
            "INSERT INTO tasks (title, prompt, priority, max_iterations) VALUES (?, ?, ?, ?)",
            (title, prompt, priority, max_iterations),
        )
        self.conn.commit()
        return cur.lastrowid

    def add_tasks_batch(self, tasks: list[tuple[str, str, int]]) -> list[int]:
        """Insert multiple tasks. Each tuple: (title, prompt, priority)."""
        ids = []
        for title, prompt, priority in tasks:
            cur = self.conn.execute(
                "INSERT INTO tasks (title, prompt, priority) VALUES (?, ?, ?)",
                (title, prompt, priority),
            )
            ids.append(cur.lastrowid)
        self.conn.commit()
        return ids

    def update_task(self, task_id: int, **kwargs):
        """Update task fields by keyword arguments."""
        if not kwargs:
            return
        valid_fields = {
            "title", "prompt", "status", "priority", "max_iterations", "result",
            "cost_usd", "input_tokens", "output_tokens", "num_turns",
            "duration_ms", "error", "started_at", "completed_at",
        }
        fields = {k: v for k, v in kwargs.items() if k in valid_fields}
        if not fields:
            return
        set_clause = ", ".join(f"{k} = ?" for k in fields)
        values = list(fields.values()) + [task_id]
        self.conn.execute(
            f"UPDATE tasks SET {set_clause} WHERE id = ?", values
        )
        self.conn.commit()

    def delete_task(self, task_id: int):
        self.conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        self.conn.commit()

    def clear_all_tasks(self):
        """Delete all tasks from the database."""
        self.conn.execute("DELETE FROM tasks")
        self.conn.commit()

    def get_next_pending(self) -> Optional[Task]:
        row = self.conn.execute(
            "SELECT * FROM tasks WHERE status = 'pending' "
            "ORDER BY priority DESC, id ASC LIMIT 1"
        ).fetchone()
        return self._row_to_task(row) if row else None

    def get_stats(self) -> dict:
        """Return counts by status."""
        rows = self.conn.execute(
            "SELECT status, COUNT(*) as cnt FROM tasks GROUP BY status"
        ).fetchall()
        stats = {r["status"]: r["cnt"] for r in rows}
        stats["total"] = sum(stats.values())
        return stats

    # ── Settings ──

    def get_setting(self, key: str, default: str = "") -> str:
        row = self.conn.execute(
            "SELECT value FROM settings WHERE key = ?", (key,)
        ).fetchone()
        return row["value"] if row else default

    def set_setting(self, key: str, value: str):
        self.conn.execute(
            "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
            (key, value),
        )
        self.conn.commit()

    def close(self):
        if self._conn:
            self._conn.close()
            self._conn = None
