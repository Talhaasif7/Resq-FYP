"""Administrator-tunable platform settings with a short in-process cache."""
import json
import logging
import time
from datetime import datetime, timezone
from functools import lru_cache

from pydantic import BaseModel, ConfigDict, Field

from app.core.config import settings
from app.db.sqlite import SQLiteDatabase
from app.db.supabase import database_request

logger = logging.getLogger(__name__)
CACHE_SECONDS = 30


class PlatformSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # FR-06: reports scoring below this are SUSPICIOUS (default 40).
    suspicious_threshold: int = Field(default=40, ge=10, le=90)


class SettingsView(PlatformSettings):
    updated_at: datetime | None = None
    updated_by: str | None = None


class _Cached:
    def __init__(self):
        self._value: SettingsView | None = None
        self._loaded = 0.0

    def current(self) -> SettingsView:
        if self._value is None or time.monotonic() - self._loaded > CACHE_SECONDS:
            try:
                self._value = self._read()
            except Exception:
                # A settings outage must never block report submission.
                logger.warning("Platform settings unavailable; using defaults")
                self._value = self._value or SettingsView()
            self._loaded = time.monotonic()
        return self._value

    def update(self, data: PlatformSettings, admin_id: str) -> SettingsView:
        self._write(data, admin_id)
        self._value = None
        return self.current()

    def _read(self) -> SettingsView: ...

    def _write(self, data: PlatformSettings, admin_id: str) -> None: ...


class SQLiteSettingsRepository(_Cached, SQLiteDatabase):
    def __init__(self, path: str):
        _Cached.__init__(self)
        SQLiteDatabase.__init__(self, path)
        with self.connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS app_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL, "
                       "updated_by TEXT, updated_at TEXT NOT NULL)")

    def _read(self) -> SettingsView:
        with self.connect() as db:
            rows = db.execute("SELECT key, value, updated_by, updated_at FROM app_settings").fetchall()
        return _view([{"key": k, "value": json.loads(v), "updated_by": by, "updated_at": at} for k, v, by, at in rows])

    def _write(self, data: PlatformSettings, admin_id: str) -> None:
        stamp = datetime.now(timezone.utc).isoformat()
        with self.connect() as db:
            for key, value in data.model_dump().items():
                db.execute("INSERT INTO app_settings(key,value,updated_by,updated_at) VALUES(?,?,?,?) ON CONFLICT(key) "
                           "DO UPDATE SET value=excluded.value, updated_by=excluded.updated_by, updated_at=excluded.updated_at",
                           (key, json.dumps(value), admin_id, stamp))


class SupabaseSettingsRepository(_Cached):
    def _read(self) -> SettingsView:
        return _view(database_request("GET", "app_settings", params={"select": "key,value,updated_by,updated_at"}))

    def _write(self, data: PlatformSettings, admin_id: str) -> None:
        stamp = datetime.now(timezone.utc).isoformat()
        for key, value in data.model_dump().items():
            database_request("POST", "app_settings", params={"on_conflict": "key"},
                             body={"key": key, "value": value, "updated_by": admin_id, "updated_at": stamp},
                             prefer="resolution=merge-duplicates,return=representation")


def _view(rows: list[dict]) -> SettingsView:
    known = PlatformSettings.model_fields
    values = {row["key"]: row["value"] for row in rows if row["key"] in known}
    latest = max(rows, key=lambda row: str(row["updated_at"]), default=None)
    try:
        base = PlatformSettings(**values)
    except ValueError:
        logger.warning("Stored platform settings invalid; using defaults")
        base = PlatformSettings()
    return SettingsView(**base.model_dump(), updated_at=latest["updated_at"] if latest else None,
                        updated_by=latest["updated_by"] if latest else None)


SettingsRepository = SQLiteSettingsRepository | SupabaseSettingsRepository


@lru_cache(maxsize=1)
def get_settings_repository() -> SettingsRepository:
    if settings.REPORT_STORE == "supabase":
        return SupabaseSettingsRepository()
    return SQLiteSettingsRepository(settings.SQLITE_PATH)
