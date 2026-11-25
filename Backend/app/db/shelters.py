"""Shelter storage: SQLite for development, Supabase/PostGIS in production."""
import json
from datetime import datetime, timezone
from functools import lru_cache
from uuid import uuid4

from app.core.config import settings
from app.db.sqlite import SQLiteDatabase
from app.db.supabase import database_request
from app.models.shelters import NearbyShelter, ShelterInput, ShelterRecord
from app.services.geo import distance_km

SEARCH_RADII_KM = (20, 50, 100)



def build_record(shelter_id: str, data: ShelterInput) -> ShelterRecord:
    return ShelterRecord(id=shelter_id, updatedAt=datetime.now(timezone.utc), **data.model_dump())


def public_payload(record: ShelterRecord) -> dict:
    return record.model_dump(mode="json", exclude={"active"})


class SQLiteShelterRepository(SQLiteDatabase):
    def __init__(self, path: str):
        super().__init__(path)
        with self.connect() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS shelters (
                id TEXT PRIMARY KEY, payload TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1,
                latitude REAL NOT NULL, longitude REAL NOT NULL, updated_by TEXT NOT NULL,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")

    def _records(self, active_only: bool) -> list[ShelterRecord]:
        where = " WHERE active=1" if active_only else ""
        with self.connect() as db:
            rows = db.execute(f"SELECT payload, active FROM shelters{where} "
                              "ORDER BY json_extract(payload,'$.city'), json_extract(payload,'$.name') LIMIT 500").fetchall()
        return [ShelterRecord(**json.loads(payload), active=bool(active)) for payload, active in rows]

    def list_active(self) -> list[ShelterRecord]:
        return self._records(True)

    def list_all(self) -> list[ShelterRecord]:
        return self._records(False)

    def within(self, latitude: float, longitude: float, radius_km: int) -> list[NearbyShelter]:
        found = []
        for record in self.list_active():
            distance = distance_km(latitude, longitude, record.latitude, record.longitude)
            if distance <= radius_km:
                found.append(NearbyShelter(**public_payload(record), distanceKm=round(distance, 2)))
        return sorted(found, key=lambda item: item.distanceKm)[:100]

    def create(self, data: ShelterInput, admin_id: str) -> ShelterRecord:
        record = build_record(str(uuid4()), data)
        with self.connect() as db:
            db.execute("INSERT INTO shelters(id,payload,active,latitude,longitude,updated_by) VALUES(?,?,?,?,?,?)",
                       (record.id, json.dumps(public_payload(record)), record.active, record.latitude,
                        record.longitude, admin_id))
        return record

    def update(self, shelter_id: str, data: ShelterInput, admin_id: str) -> ShelterRecord | None:
        record = build_record(shelter_id, data)
        with self.connect() as db:
            changed = db.execute("UPDATE shelters SET payload=?,active=?,latitude=?,longitude=?,updated_by=?,"
                                 "updated_at=CURRENT_TIMESTAMP WHERE id=?",
                                 (json.dumps(public_payload(record)), record.active, record.latitude,
                                  record.longitude, admin_id, shelter_id)).rowcount
        return record if changed else None

    def get(self, shelter_id: str) -> ShelterRecord | None:
        with self.connect() as db:
            row = db.execute("SELECT payload, active FROM shelters WHERE id=?", (shelter_id,)).fetchone()
        return ShelterRecord(**json.loads(row[0]), active=bool(row[1])) if row else None


class SupabaseShelterRepository:
    def _parse(self, rows: list[dict]) -> list[ShelterRecord]:
        return [ShelterRecord(**row["payload"], active=row["active"]) for row in rows]

    def list_active(self) -> list[ShelterRecord]:
        return self._parse(database_request("GET", "shelters",
                                            params={"select": "payload,active", "active": "eq.true", "limit": 500}))

    def list_all(self) -> list[ShelterRecord]:
        return self._parse(database_request("GET", "shelters", params={"select": "payload,active", "limit": 500}))

    def within(self, latitude: float, longitude: float, radius_km: int) -> list[NearbyShelter]:
        # PostGIS ST_DWithin on the GiST-indexed geography column (migration 02).
        rows = database_request("POST", "rpc/nearby_shelters",
                                body={"p_lat": latitude, "p_lng": longitude, "p_radius_m": radius_km * 1000})
        return [NearbyShelter(**row["payload"], distanceKm=round(row["distance_m"] / 1000, 2)) for row in rows]

    def _row(self, record: ShelterRecord) -> dict:
        return {"payload": public_payload(record), "active": record.active, "latitude": record.latitude,
                "longitude": record.longitude, "updated_at": record.updatedAt.isoformat()}

    def create(self, data: ShelterInput, admin_id: str) -> ShelterRecord:
        record = build_record(str(uuid4()), data)
        database_request("POST", "shelters", body={"id": record.id, **self._row(record)})
        return record

    def update(self, shelter_id: str, data: ShelterInput, admin_id: str) -> ShelterRecord | None:
        record = build_record(shelter_id, data)
        rows = database_request("PATCH", "shelters", params={"id": f"eq.{shelter_id}"}, body=self._row(record))
        return record if rows else None

    def get(self, shelter_id: str) -> ShelterRecord | None:
        rows = self._parse(database_request("GET", "shelters",
                                            params={"select": "payload,active", "id": f"eq.{shelter_id}"}))
        return rows[0] if rows else None


ShelterRepository = SQLiteShelterRepository | SupabaseShelterRepository


@lru_cache(maxsize=1)
def get_shelter_repository() -> ShelterRepository:
    if settings.REPORT_STORE == "supabase":
        return SupabaseShelterRepository()
    return SQLiteShelterRepository(settings.SQLITE_PATH)
