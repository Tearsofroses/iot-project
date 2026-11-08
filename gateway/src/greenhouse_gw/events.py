"""N06 / T10: event log in SQLite, each event with a snapshot of the data around it."""
from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path

from .ai import Event

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts REAL NOT NULL, node TEXT NOT NULL, type TEXT NOT NULL, severity TEXT NOT NULL,
  message TEXT NOT NULL, metric TEXT, value REAL, score REAL,
  snapshot TEXT, ack INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS events_ts ON events(ts);
"""


class EventStore:
    def __init__(self, path: str | Path) -> None:
        path = Path(path)
        if str(path) != ":memory:":
            path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock:
            self._db.executescript(SCHEMA)

    def add(self, ev: Event, snapshot: dict | None = None) -> int:
        with self._lock:
            cur = self._db.execute(
                "INSERT INTO events (ts,node,type,severity,message,metric,value,score,snapshot) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (ev.ts, ev.node, ev.type, ev.severity, ev.message, ev.metric, ev.value, ev.score,
                 json.dumps(snapshot) if snapshot else None))
            self._db.commit()
            return int(cur.lastrowid)

    def list(self, limit: int = 100, node: str | None = None, severity: str | None = None) -> list[dict]:
        q, args = "SELECT id,ts,node,type,severity,message,metric,value,score,ack FROM events", []
        cond = []
        if node:
            cond.append("node = ?")
            args.append(node)
        if severity:
            cond.append("severity = ?")
            args.append(severity)
        if cond:
            q += " WHERE " + " AND ".join(cond)
        q += " ORDER BY id DESC LIMIT ?"
        args.append(limit)
        with self._lock:
            return [dict(r) for r in self._db.execute(q, args)]

    def get(self, event_id: int) -> dict | None:
        with self._lock:
            r = self._db.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
        if not r:
            return None
        d = dict(r)
        d["snapshot"] = json.loads(d["snapshot"]) if d["snapshot"] else None
        return d

    def ack(self, event_id: int) -> bool:
        with self._lock:
            n = self._db.execute("UPDATE events SET ack = 1 WHERE id = ?", (event_id,)).rowcount
            self._db.commit()
        return n > 0

    def clear(self) -> int:
        with self._lock:
            n = self._db.execute("DELETE FROM events").rowcount
            self._db.commit()
        return n

    def count(self) -> int:
        with self._lock:
            return int(self._db.execute("SELECT COUNT(*) FROM events").fetchone()[0])
