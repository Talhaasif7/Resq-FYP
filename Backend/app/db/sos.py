"""SOS signal storage. GPS locations are private: only the sender and verified
responders can read them, always through the authenticated API."""
import logging
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from uuid import uuid4

from app.core.config import settings
from app.db.sqlite import SQLiteDatabase
from app.db.supabase import database_request
from app.models.sos import OPEN_STATUSES, SOSInput, SOSLocationUpdate, SOSSignal

logger = logging.getLogger(__name__)
COLUMNS = "id,user_id,status,latitude,longitude,accuracy_m,location_source,created_at,updated_at,acknowledged_by,acknowledged_at"
# Open signals older than this drop out of the responder queue.
OPEN_WINDOW = timedelta(hours=24)


class SOSConflict(Exception):
    """The signal is not in a state that allows this change."""


def now() -> datetime:
    return datetime.now(timezone.utc)


def to_signal(row: dict) -> SOSSignal:
    return SOSSignal(**{key: row[key] for key in SOSSignal.model_fields if key in row})


class SQLiteSOSRepository(SQLiteDatabase):
    def __init__(self, path: str):
        super().__init__(path)
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS sos_signals (
                    id TEXT PRIMARY KEY, user_id TEXT NOT NULL, status TEXT NOT NULL,
                    latitude REAL NOT NULL, longitude REAL NOT NULL, accuracy_m REAL,
                    location_source TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                    acknowledged_by TEXT, acknowledged_at TEXT, closed_by TEXT, closed_at TEXT
                );
                CREATE UNIQUE INDEX IF NOT EXISTS sos_one_open_per_user ON sos_signals(user_id)
                    WHERE status IN ('active','acknowledged');
            """)

    def _rows(self, db, where: str, args: tuple) -> list[dict]:
        cursor = db.execute(f"SELECT {COLUMNS} FROM sos_signals WHERE {where}", args)
        names = [item[0] for item in cursor.description]
        return [dict(zip(names, row)) for row in cursor.fetchall()]

    def open_for_user(self, user_id: str) -> dict | None:
        with self.connect() as db:
            rows = self._rows(db, "user_id=? AND status IN ('active','acknowledged') AND created_at>?",
                              (user_id, (now() - OPEN_WINDOW).isoformat()))
        return rows[0] if rows else None

    def create_or_refresh(self, user_id: str, signal: SOSInput) -> tuple[dict, bool]:
        """Return (signal, created). A second SOS updates the open one's location."""
        stamp = now().isoformat()
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            # Expired open signals must not block a new emergency.
            db.execute("UPDATE sos_signals SET status='resolved', closed_at=? WHERE user_id=? AND "
                       "status IN ('active','acknowledged') AND created_at<=?",
                       (stamp, user_id, (now() - OPEN_WINDOW).isoformat()))
            existing = self._rows(db, "user_id=? AND status IN ('active','acknowledged')", (user_id,))
            if existing:
                db.execute("UPDATE sos_signals SET latitude=?, longitude=?, accuracy_m=?, location_source=?, updated_at=? "
                           "WHERE id=?", (signal.latitude, signal.longitude, signal.accuracy_m,
                                          signal.location_source, stamp, existing[0]["id"]))
                return self._rows(db, "id=?", (existing[0]["id"],))[0], False
            signal_id = str(uuid4())
            db.execute("INSERT INTO sos_signals(id,user_id,status,latitude,longitude,accuracy_m,location_source,created_at,updated_at) "
                       "VALUES(?,?,?,?,?,?,?,?,?)", (signal_id, user_id, "active", signal.latitude, signal.longitude,
                                                     signal.accuracy_m, signal.location_source, stamp, stamp))
            return self._rows(db, "id=?", (signal_id,))[0], True

    def update_location(self, signal_id: str, user_id: str, update: SOSLocationUpdate) -> dict | None:
        with self.connect() as db:
            changed = db.execute("UPDATE sos_signals SET latitude=?, longitude=?, accuracy_m=?, location_source='gps', updated_at=? "
                                 "WHERE id=? AND user_id=? AND status IN ('active','acknowledged')",
                                 (update.latitude, update.longitude, update.accuracy_m, now().isoformat(),
                                  signal_id, user_id)).rowcount
            return self._rows(db, "id=?", (signal_id,))[0] if changed else None

    def transition(self, signal_id: str, actor_id: str, target: str, *, owner: str | None = None) -> dict | None:
        """Move an open signal to acknowledged, resolved or cancelled."""
        allowed = {"acknowledged": ("active",), "resolved": OPEN_STATUSES, "cancelled": OPEN_STATUSES}[target]
        stamp = now().isoformat()
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            rows = self._rows(db, "id=?" + (" AND user_id=?" if owner else ""), (signal_id, owner) if owner else (signal_id,))
            if not rows:
                return None
            if rows[0]["status"] not in allowed:
                raise SOSConflict(rows[0]["status"])
            if target == "acknowledged":
                db.execute("UPDATE sos_signals SET status=?, acknowledged_by=?, acknowledged_at=?, updated_at=? WHERE id=?",
                           (target, actor_id, stamp, stamp, signal_id))
            else:
                db.execute("UPDATE sos_signals SET status=?, closed_by=?, closed_at=?, updated_at=? WHERE id=?",
                           (target, actor_id, stamp, stamp, signal_id))
            return self._rows(db, "id=?", (signal_id,))[0]

    def open_signals(self) -> list[dict]:
        with self.connect() as db:
            return self._rows(db, "status IN ('active','acknowledged') AND created_at>? ORDER BY "
                                  "CASE status WHEN 'active' THEN 0 ELSE 1 END, created_at DESC LIMIT 200",
                              ((now() - OPEN_WINDOW).isoformat(),))


class SupabaseSOSRepository:
    def _get(self, **filters: str) -> list[dict]:
        return database_request("GET", "sos_signals", params={"select": COLUMNS, **filters})

    def open_for_user(self, user_id: str) -> dict | None:
        rows = self._get(user_id=f"eq.{user_id}", status="in.(active,acknowledged)",
                         created_at=f"gt.{(now() - OPEN_WINDOW).isoformat()}", limit="1")
        return rows[0] if rows else None

    def create_or_refresh(self, user_id: str, signal: SOSInput) -> tuple[dict, bool]:
        import httpx
        try:
            return self._create_or_refresh(user_id, signal)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code not in (400, 404):
                raise
            # Migration 12 not applied yet: an SOS must still be recorded, using
            # the original schema. Lifecycle features need the migration.
            logger.error("SOS lifecycle schema missing (apply migration 12); recorded with the legacy schema")
            signal_id, stamp = str(uuid4()), now().isoformat()
            database_request("POST", "sos_signals", body={"id": signal_id, "user_id": user_id,
                             "latitude": signal.latitude, "longitude": signal.longitude}, prefer="return=minimal")
            return {"id": signal_id, "user_id": user_id, "status": "active", "latitude": signal.latitude,
                    "longitude": signal.longitude, "accuracy_m": signal.accuracy_m,
                    "location_source": signal.location_source, "created_at": stamp, "updated_at": stamp,
                    "acknowledged_by": None, "acknowledged_at": None}, True

    def _create_or_refresh(self, user_id: str, signal: SOSInput) -> tuple[dict, bool]:
        import httpx
        stamp = now().isoformat()
        database_request("PATCH", "sos_signals", params={"user_id": f"eq.{user_id}", "status": "in.(active,acknowledged)",
                         "created_at": f"lte.{(now() - OPEN_WINDOW).isoformat()}"},
                         body={"status": "resolved", "closed_at": stamp})
        values = {"latitude": signal.latitude, "longitude": signal.longitude, "accuracy_m": signal.accuracy_m,
                  "location_source": signal.location_source, "updated_at": stamp}
        existing = self.open_for_user(user_id)
        if existing:
            rows = database_request("PATCH", "sos_signals", params={"id": f"eq.{existing['id']}", "select": COLUMNS}, body=values)
            return rows[0], False
        try:
            rows = database_request("POST", "sos_signals", params={"select": COLUMNS}, body={
                "id": str(uuid4()), "user_id": user_id, "status": "active", "created_at": stamp, **values})
        except httpx.HTTPStatusError as exc:
            # A concurrent tap created it first (one-open-per-user index): refresh that one.
            if exc.response.status_code != 409:
                raise
            existing = self.open_for_user(user_id)
            rows = database_request("PATCH", "sos_signals", params={"id": f"eq.{existing['id']}", "select": COLUMNS}, body=values)
        return rows[0], True

    def update_location(self, signal_id: str, user_id: str, update: SOSLocationUpdate) -> dict | None:
        rows = database_request("PATCH", "sos_signals", params={
            "id": f"eq.{signal_id}", "user_id": f"eq.{user_id}", "status": "in.(active,acknowledged)", "select": COLUMNS},
            body={**update.model_dump(), "location_source": "gps", "updated_at": now().isoformat()})
        return rows[0] if rows else None

    def transition(self, signal_id: str, actor_id: str, target: str, *, owner: str | None = None) -> dict | None:
        allowed = {"acknowledged": ("active",), "resolved": OPEN_STATUSES, "cancelled": OPEN_STATUSES}[target]
        filters = {"id": f"eq.{signal_id}"} | ({"user_id": f"eq.{owner}"} if owner else {})
        current = self._get(**filters)
        if not current:
            return None
        stamp = now().isoformat()
        changes = ({"status": target, "acknowledged_by": actor_id, "acknowledged_at": stamp} if target == "acknowledged"
                   else {"status": target, "closed_by": actor_id, "closed_at": stamp})
        # The status filter makes the transition conditional, like the SQLite lock.
        rows = database_request("PATCH", "sos_signals", params={**filters, "status": f"in.({','.join(allowed)})",
                                "select": COLUMNS}, body={**changes, "updated_at": stamp})
        if not rows:
            raise SOSConflict(current[0]["status"])
        return rows[0]

    def open_signals(self) -> list[dict]:
        rows = self._get(status="in.(active,acknowledged)", created_at=f"gt.{(now() - OPEN_WINDOW).isoformat()}",
                         order="created_at.desc", limit="200")
        return sorted(rows, key=lambda row: row["status"] != "active")


SOSRepository = SQLiteSOSRepository | SupabaseSOSRepository


@lru_cache(maxsize=1)
def get_sos_repository() -> SOSRepository:
    if settings.REPORT_STORE == "supabase":
        return SupabaseSOSRepository()
    return SQLiteSOSRepository(settings.SQLITE_PATH)
