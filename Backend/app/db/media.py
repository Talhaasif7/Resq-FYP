"""Private incident evidence. Browser users never receive storage credentials."""
from dataclasses import dataclass
from functools import lru_cache
from typing import Literal, Protocol

from app.core.config import settings
from app.core.transport import get_http_client
from app.db.sqlite import SQLiteDatabase
from app.db.supabase import database_request

MediaKind = Literal["image", "audio", "video"]


@dataclass(frozen=True)
class IncidentMedia:
    id: str
    report_id: str
    kind: MediaKind
    content_type: str
    size: int
    language: str | None
    created_at: str


class MediaRepository(Protocol):
    def report_access(self, report_id: str) -> tuple[str, str, str] | None: ...
    def count(self, report_id: str) -> int: ...
    def save(self, media: IncidentMedia, content: bytes) -> None: ...
    def list(self, report_id: str) -> list[IncidentMedia]: ...
    def read(self, report_id: str, media_id: str) -> tuple[IncidentMedia, bytes] | None: ...


class SQLiteMediaRepository(SQLiteDatabase):
    def __init__(self, path: str):
        super().__init__(path)
        with self.connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS incident_media (
                    id TEXT PRIMARY KEY,
                    report_id TEXT NOT NULL REFERENCES reports(id) ON DELETE CASCADE,
                    kind TEXT NOT NULL,
                    content_type TEXT NOT NULL,
                    size INTEGER NOT NULL,
                    language TEXT,
                    created_at TEXT NOT NULL,
                    content BLOB NOT NULL
                )
            """)
            db.execute("CREATE INDEX IF NOT EXISTS incident_media_report ON incident_media(report_id)")

    def report_access(self, report_id: str) -> tuple[str, str, str] | None:
        with self.connect() as db:
            row = db.execute(
                "SELECT reporter_id, json_extract(payload, '$.status'), json_extract(payload, '$.source') "
                "FROM reports WHERE id=?", (report_id,)
            ).fetchone()
        return tuple(row) if row else None

    def count(self, report_id: str) -> int:
        with self.connect() as db:
            return db.execute("SELECT count(*) FROM incident_media WHERE report_id=?", (report_id,)).fetchone()[0]

    def save(self, media: IncidentMedia, content: bytes) -> None:
        with self.connect() as db:
            db.execute(
                "INSERT INTO incident_media VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (media.id, media.report_id, media.kind, media.content_type, media.size,
                 media.language, media.created_at, content),
            )

    def list(self, report_id: str) -> list[IncidentMedia]:
        with self.connect() as db:
            rows = db.execute(
                "SELECT id, report_id, kind, content_type, size, language, created_at "
                "FROM incident_media WHERE report_id=? ORDER BY created_at", (report_id,)
            ).fetchall()
        return [IncidentMedia(*row) for row in rows]

    def read(self, report_id: str, media_id: str) -> tuple[IncidentMedia, bytes] | None:
        with self.connect() as db:
            row = db.execute(
                "SELECT id, report_id, kind, content_type, size, language, created_at, content "
                "FROM incident_media WHERE report_id=? AND id=?", (report_id, media_id)
            ).fetchone()
        return (IncidentMedia(*row[:7]), row[7]) if row else None


class SupabaseMediaRepository:
    bucket = "report-evidence"

    def report_access(self, report_id: str) -> tuple[str, str, str] | None:
        rows = database_request("GET", "incidents", params={
            "select": "reporter_id,payload", "id": f"eq.{report_id}", "limit": 1,
        })
        if not rows:
            return None
        row = rows[0]
        return row["reporter_id"], row["payload"].get("status", "pending"), row["payload"].get("source", "community")

    def count(self, report_id: str) -> int:
        return len(database_request("GET", "incident_media", params={
            "select": "id", "report_id": f"eq.{report_id}", "limit": 5,
        }))

    @staticmethod
    def _meta(row: dict) -> IncidentMedia:
        return IncidentMedia(
            id=row["id"], report_id=row["report_id"], kind=row["kind"],
            content_type=row["content_type"], size=row["size"], language=row["language"],
            created_at=row["created_at"],
        )

    def _object_url(self, report_id: str, media_id: str) -> str:
        return f"{settings.SUPABASE_URL.rstrip('/')}/storage/v1/object/{self.bucket}/{report_id}/{media_id}"

    def _headers(self) -> dict[str, str]:
        return {
            "apikey": settings.SUPABASE_SERVICE_ROLE_KEY,
            "Authorization": f"Bearer {settings.SUPABASE_SERVICE_ROLE_KEY}",
        }

    def save(self, media: IncidentMedia, content: bytes) -> None:
        client = get_http_client()
        response = client.post(
            self._object_url(media.report_id, media.id),
            headers={**self._headers(), "Content-Type": media.content_type, "x-upsert": "false"},
            content=content,
            timeout=60,
        )
        response.raise_for_status()
        try:
            database_request("POST", "incident_media", body={
                "id": media.id, "report_id": media.report_id, "kind": media.kind,
                "content_type": media.content_type, "size": media.size,
                "language": media.language, "created_at": media.created_at,
            })
        except Exception:
            try:
                client.delete(self._object_url(media.report_id, media.id), headers=self._headers())
            except Exception:
                pass
            raise

    def list(self, report_id: str) -> list[IncidentMedia]:
        rows = database_request("GET", "incident_media", params={
            "select": "id,report_id,kind,content_type,size,language,created_at",
            "report_id": f"eq.{report_id}", "order": "created_at.asc", "limit": 4,
        })
        return [self._meta(row) for row in rows]

    def read(self, report_id: str, media_id: str) -> tuple[IncidentMedia, bytes] | None:
        rows = database_request("GET", "incident_media", params={
            "select": "id,report_id,kind,content_type,size,language,created_at",
            "report_id": f"eq.{report_id}", "id": f"eq.{media_id}", "limit": 1,
        })
        if not rows:
            return None
        response = get_http_client().get(self._object_url(report_id, media_id), headers=self._headers(), timeout=60)
        response.raise_for_status()
        return self._meta(rows[0]), response.content


@lru_cache(maxsize=1)
def get_media_repository() -> MediaRepository:
    if settings.REPORT_STORE == "supabase":
        return SupabaseMediaRepository()
    from app.db.reports import get_report_repository
    get_report_repository()
    return SQLiteMediaRepository(settings.SQLITE_PATH)
