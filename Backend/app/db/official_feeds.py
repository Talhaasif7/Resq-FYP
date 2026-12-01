"""Atomic ingestion/review with durable deduplication and publication."""
from functools import lru_cache
from typing import Protocol

from app.core.config import settings
from app.db.reports import SQLiteReportRepository
from app.db.sqlite import SQLiteDatabase
from app.db.supabase import database_request
from app.models.official_feeds import ADVISORY_SOURCE_IDS, OfficialRecord
from app.models.reports import Crisis


class OfficialConflict(Exception):
    pass


class OfficialRepository(Protocol):
    def ingest(self, record: OfficialRecord, incident: Crisis | None) -> OfficialRecord: ...
    def pending(self) -> list[OfficialRecord]: ...
    def cap_advisories(self) -> list[OfficialRecord]: ...
    def get(self, record_id: str) -> OfficialRecord | None: ...
    def decide(self, record: OfficialRecord, incident: Crisis | None, revision: int) -> OfficialRecord: ...


class SQLiteOfficialRepository(SQLiteDatabase):
    def __init__(self, path: str):
        SQLiteReportRepository(path)
        super().__init__(path)
        with self.connect() as db:
            db.executescript("""
              CREATE TABLE IF NOT EXISTS official_events(id TEXT PRIMARY KEY,payload TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS official_audit(
                id INTEGER PRIMARY KEY,event_id TEXT NOT NULL,payload TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
            """)

    @staticmethod
    def _publish(db, incident: Crisis, record: OfficialRecord) -> None:
        db.execute("INSERT INTO reports VALUES(?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
                   "payload=excluded.payload,verified=excluded.verified,created_at=excluded.created_at",
                   (incident.id, "official-feed", incident.model_dump_json(), True, incident.createdAt.isoformat()))
        db.execute("INSERT INTO official_lifecycle VALUES(?,?) ON CONFLICT(report_id) DO UPDATE SET expires_at=excluded.expires_at",
                   (incident.id,record.candidate["expires_at"]))

    def ingest(self, record: OfficialRecord, incident: Crisis | None) -> OfficialRecord:
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT payload FROM official_events WHERE id=?", (record.id,)).fetchone()
            if row:
                old = OfficialRecord.model_validate_json(row[0])
                if old.fingerprint == record.fingerprint:
                    return old
                # Changed advisories always need review; never silently overwrite an approved alert.
                record.revision = old.revision + 1
                record.status = "PENDING_ADMIN_REVIEW"
                record.reasons.append("Source event changed; review the revised advisory")
            if incident and record.status == "PUBLISHED":
                duplicate = db.execute("SELECT 1 FROM reports WHERE id<>? AND "
                    "json_extract(payload,'$.category')=? AND abs(json_extract(payload,'$.latitude')-?)<0.01 "
                    "AND abs(json_extract(payload,'$.longitude')-?)<0.01 AND "
                    "abs(julianday(created_at)-julianday(?))<0.041667 AND "
                    "(lower(json_extract(payload,'$.title'))=lower(?) OR lower(json_extract(payload,'$.description'))=lower(?)) LIMIT 1",
                    (incident.id,incident.category,incident.latitude,incident.longitude,incident.createdAt.isoformat(),incident.title,incident.description)).fetchone()
                if duplicate:
                    record.status = "PENDING_ADMIN_REVIEW"
                    record.reasons.append("Possible duplicate of an existing incident")
                else:
                    self._publish(db, incident, record)
            db.execute("INSERT INTO official_events VALUES(?,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload",
                       (record.id,record.model_dump_json()))
            db.execute("INSERT INTO official_audit(event_id,payload) VALUES(?,?)", (record.id,record.model_dump_json()))
        return record

    def pending(self) -> list[OfficialRecord]:
        with self.connect() as db:
            rows = db.execute("SELECT payload FROM official_events WHERE json_extract(payload,'$.status')='PENDING_ADMIN_REVIEW' "
                              "ORDER BY json_extract(payload,'$.received_at') LIMIT 100").fetchall()
        return [OfficialRecord.model_validate_json(row[0]) for row in rows]

    def cap_advisories(self) -> list[OfficialRecord]:
        with self.connect() as db:
            rows = db.execute(
                "SELECT payload FROM official_events WHERE "
                f"json_extract(payload,'$.source_id') IN ({','.join('?' * len(ADVISORY_SOURCE_IDS))}) AND "
                "json_extract(payload,'$.status')='PENDING_ADMIN_REVIEW' "
                "ORDER BY json_extract(payload,'$.received_at') DESC LIMIT 100", ADVISORY_SOURCE_IDS
            ).fetchall()
        return [OfficialRecord.model_validate_json(row[0]) for row in rows]

    def get(self, record_id: str) -> OfficialRecord | None:
        with self.connect() as db:
            row = db.execute("SELECT payload FROM official_events WHERE id=?", (record_id,)).fetchone()
        return OfficialRecord.model_validate_json(row[0]) if row else None

    def decide(self, record: OfficialRecord, incident: Crisis | None, revision: int) -> OfficialRecord:
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT payload FROM official_events WHERE id=?", (record.id,)).fetchone()
            if not row:
                raise OfficialConflict("Event not found")
            old = OfficialRecord.model_validate_json(row[0])
            if old.status != "PENDING_ADMIN_REVIEW" or old.revision != revision:
                raise OfficialConflict("Event changed; refresh the queue")
            if incident:
                self._publish(db, incident, record)
            db.execute("UPDATE official_events SET payload=? WHERE id=?", (record.model_dump_json(),record.id))
            db.execute("INSERT INTO official_audit(event_id,payload) VALUES(?,?)", (record.id,record.model_dump_json()))
        return record


class SupabaseOfficialRepository:
    def ingest(self, record: OfficialRecord, incident: Crisis | None) -> OfficialRecord:
        result = database_request("POST", "rpc/ingest_official_event", body={"p_record":record.model_dump(mode="json"),
            "p_incident":incident.model_dump(mode="json") if incident else None})
        return OfficialRecord.model_validate(result)

    def pending(self) -> list[OfficialRecord]:
        rows = database_request("GET", "official_events", params={"select":"payload", "payload->>status":"eq.PENDING_ADMIN_REVIEW",
                                                                  "order":"updated_at.asc", "limit":100})
        return [OfficialRecord.model_validate(row["payload"]) for row in rows]

    def cap_advisories(self) -> list[OfficialRecord]:
        rows = database_request("GET", "official_events", params={
            "select": "payload", "payload->>source_id": f"in.({','.join(ADVISORY_SOURCE_IDS)})",
            "payload->>status": "eq.PENDING_ADMIN_REVIEW",
            "order": "updated_at.desc", "limit": 100,
        })
        return [OfficialRecord.model_validate(row["payload"]) for row in rows]

    def get(self, record_id: str) -> OfficialRecord | None:
        rows = database_request("GET", "official_events", params={"select":"payload","id":f"eq.{record_id}","limit":1})
        return OfficialRecord.model_validate(rows[0]["payload"]) if rows else None

    def decide(self, record: OfficialRecord, incident: Crisis | None, revision: int) -> OfficialRecord:
        result = database_request("POST", "rpc/review_official_event", body={"p_record":record.model_dump(mode="json"),
            "p_incident":incident.model_dump(mode="json") if incident else None,"p_revision":revision})
        if result is None:
            raise OfficialConflict("Event changed; refresh the queue")
        return OfficialRecord.model_validate(result)


@lru_cache
def get_official_repository() -> OfficialRepository:
    return SupabaseOfficialRepository() if settings.REPORT_STORE == "supabase" else SQLiteOfficialRepository(settings.SQLITE_PATH)
