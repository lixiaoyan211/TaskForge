import hashlib
import json
import os
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path


def uid() -> str:
    return uuid.uuid4().hex


def dumps(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def key_for(value) -> str:
    return hashlib.sha256(dumps(value).encode()).hexdigest()


def atomic_json(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        stream.write(dumps(value))
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def safe_path(root: Path, relative: str) -> Path:
    p = Path(relative)
    if p.is_absolute() or p.drive or ".." in p.parts or ":" in relative:
        raise PermissionError("Only task-relative paths without traversal are allowed")
    resolved = (root / p).resolve()
    if not resolved.is_relative_to(root.resolve()):
        raise PermissionError("Path escapes the task workspace")
    return resolved


class Store:
    def __init__(self, home: str | Path):
        self.home = Path(home).resolve()
        self.home.mkdir(parents=True, exist_ok=True)
        self.db = self.home / "agentloop.db"
        with self.connect() as c:
            c.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS records (
              kind TEXT NOT NULL, id TEXT NOT NULL, task_id TEXT NOT NULL,
              payload TEXT NOT NULL, updated REAL NOT NULL,
              PRIMARY KEY(kind,id));
            CREATE INDEX IF NOT EXISTS records_task ON records(task_id,kind,updated);
            CREATE TABLE IF NOT EXISTS events (
              id INTEGER PRIMARY KEY, task_id TEXT NOT NULL, type TEXT NOT NULL,
              payload TEXT NOT NULL, created REAL NOT NULL);
            CREATE INDEX IF NOT EXISTS events_task ON events(task_id,id);
            CREATE TABLE IF NOT EXISTS charges (
              id TEXT PRIMARY KEY, task_id TEXT NOT NULL, reserved REAL NOT NULL,
              actual REAL, usage TEXT, created REAL NOT NULL);
            """)

    @contextmanager
    def connect(self):
        c = sqlite3.connect(self.db, timeout=30)
        c.row_factory = sqlite3.Row
        try:
            with c:
                yield c
        finally:
            c.close()

    @staticmethod
    def _put(c, kind, identifier, task_id, value):
        c.execute(
            "INSERT INTO records VALUES(?,?,?,?,?) ON CONFLICT(kind,id) "
            "DO UPDATE SET payload=excluded.payload,updated=excluded.updated",
            (kind, identifier, task_id, dumps(value), time.time()),
        )

    def put(self, kind, identifier, task_id, value):
        with self.connect() as c:
            self._put(c, kind, identifier, task_id, value)

    def get(self, kind, identifier):
        with self.connect() as c:
            row = c.execute("SELECT payload FROM records WHERE kind=? AND id=?",
                            (kind, identifier)).fetchone()
        if row is None:
            raise KeyError(f"Missing {kind}: {identifier}")
        return json.loads(row[0])

    def list(self, kind, task_id=None):
        query = "SELECT payload FROM records WHERE kind=?"
        args = [kind]
        if task_id is not None:
            query += " AND task_id=?"
            args.append(task_id)
        with self.connect() as c:
            return [json.loads(r[0]) for r in c.execute(query + " ORDER BY updated", args)]

    def event(self, task_id, event_type, **data):
        with self.connect() as c:
            c.execute("INSERT INTO events(task_id,type,payload,created) VALUES(?,?,?,?)",
                      (task_id, event_type, dumps(data), time.time()))

    def events(self, task_id, after=0):
        with self.connect() as c:
            return [dict(r) | {"payload": json.loads(r["payload"])} for r in c.execute(
                "SELECT * FROM events WHERE task_id=? AND id>? ORDER BY id", (task_id, after))]

    def task_dir(self, task_id):
        if not task_id.isalnum():
            raise PermissionError("Invalid task ID")
        return self.home / "workspace" / task_id

    def finish_execution(self, execution, receipt):
        """One business transaction, after filesystem publication and validation."""
        task_id = execution["task_id"]
        with self.connect() as c:
            for kind, field in (("dataset", "datasets"), ("artifact", "artifacts")):
                for item in receipt.get(field, []):
                    identifier = item[f"{kind}_id"]
                    self._put(c, kind, identifier, task_id, item)
            execution = execution | {"status": "succeeded", "result": receipt["result"]}
            self._put(c, "execution", execution["id"], task_id, execution)

    def reserve(self, task_id, amount, ceiling):
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            used = c.execute("SELECT COALESCE(SUM(COALESCE(actual,reserved)),0) FROM charges").fetchone()[0]
            if used + amount > ceiling:
                raise RuntimeError("Global model budget exhausted")
            identifier = uid()
            c.execute("INSERT INTO charges VALUES(?,?,?,?,?,?)",
                      (identifier, task_id, amount, None, None, time.time()))
        return identifier

    def settle(self, identifier, amount, usage):
        with self.connect() as c:
            c.execute("UPDATE charges SET actual=?,usage=? WHERE id=?",
                      (amount, dumps(usage), identifier))

    def costs(self):
        with self.connect() as c:
            return [dict(r) for r in c.execute("SELECT * FROM charges ORDER BY created")]
