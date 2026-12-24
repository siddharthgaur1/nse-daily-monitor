"""The outside world: a ledger of side effects that outlives the agent process.

It plays the part of the email provider and the payment provider. It is a separate
SQLite file with synchronous=FULL, and an effect is committed before `perform`
returns, so killing the agent can never remove an effect that happened.
"""

from __future__ import annotations

import os
import sqlite3
import time
from collections import Counter
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS effects (
    id INTEGER PRIMARY KEY, action TEXT NOT NULL, key TEXT UNIQUE,
    pid INTEGER NOT NULL, at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS calls (
    id INTEGER PRIMARY KEY, kind TEXT NOT NULL, detail TEXT, pid INTEGER NOT NULL
);
"""


class World:
    def __init__(self, path: Path | str):
        self.path = str(path)
        with self._connect() as c:
            c.executescript(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.path, timeout=30)
        c.execute("PRAGMA synchronous=FULL")
        return c

    def perform(self, action: str, key: str | None) -> str:
        """Do the side effect. With a key already seen, do nothing and return the same receipt."""
        c = self._connect()
        try:
            with c:
                c.execute(
                    "INSERT INTO calls (kind, detail, pid) VALUES ('tool', ?, ?)",
                    (action, os.getpid()),
                )
                c.execute(
                    "INSERT OR IGNORE INTO effects (action, key, pid, at) VALUES (?, ?, ?, ?)",
                    (action, key, os.getpid(), time.time()),
                )
        finally:
            c.close()
        return f"receipt:{action}"

    def note_model_call(self) -> None:
        c = self._connect()
        try:
            with c:
                c.execute("INSERT INTO calls (kind, pid) VALUES ('model', ?)", (os.getpid(),))
        finally:
            c.close()

    def effects(self) -> Counter[str]:
        c = self._connect()
        try:
            return Counter(dict(c.execute("SELECT action, COUNT(*) FROM effects GROUP BY action")))
        finally:
            c.close()

    def model_calls(self) -> int:
        c = self._connect()
        try:
            return c.execute("SELECT COUNT(*) FROM calls WHERE kind='model'").fetchone()[0]
        finally:
            c.close()
