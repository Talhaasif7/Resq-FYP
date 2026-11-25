"""Request-owned SQLite connections shared by the development repositories."""
import sqlite3
from contextlib import contextmanager
from pathlib import Path


class SQLiteDatabase:
    def __init__(self, path: str):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=5)
        from hashlib import sha256
        db.create_function("resq_event_id",1,lambda payload:sha256(payload.encode()).hexdigest(),deterministic=True)
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with db:
                yield db
        finally:
            db.close()
