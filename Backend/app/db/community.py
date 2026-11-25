"""Private community storage; browser clients only receive bounded projections."""
from datetime import datetime, timezone
from functools import lru_cache
from uuid import UUID, uuid4

from app.core.config import settings
from app.db.sqlite import SQLiteDatabase
from app.db.supabase import database_request
from app.models.community import CommunityEntry, QuestionThread, Role
from app.models.reports import Crisis


FIELDS = "id,kind,crisis_id,parent_id,title,body,authority,official_verified,created_at"
COLUMNS = FIELDS.split(",")


def public_entry(row: dict) -> CommunityEntry:
    return CommunityEntry.model_validate({key: row[key] for key in COLUMNS})


def active(report: Crisis, *, resolved_at=None, expires_at=None) -> bool:
    if not report.verified or report.status != "verified" or report.source == "demo" or resolved_at:
        return False
    if expires_at and datetime.fromisoformat(str(expires_at).replace("Z", "+00:00")) <= datetime.now(timezone.utc):
        return False
    return True


class SQLiteCommunityRepository(SQLiteDatabase):
    def __init__(self, path: str):
        from app.db.reports import SQLiteReportRepository

        SQLiteReportRepository(path)
        super().__init__(path)
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS community_entries (
                    id TEXT PRIMARY KEY, kind TEXT NOT NULL CHECK(kind IN ('chat','question','answer')),
                    crisis_id TEXT REFERENCES reports(id), parent_id TEXT REFERENCES community_entries(id),
                    author_id TEXT NOT NULL, title TEXT, body TEXT NOT NULL, authority TEXT NOT NULL
                    CHECK(authority IN ('citizen','volunteer','admin')), official_verified INTEGER NOT NULL DEFAULT 0,
                    hidden INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL,
                    CHECK(length(body) BETWEEN 2 AND 2000),
                    CHECK(official_verified=0 OR (kind='answer' AND authority IN ('volunteer','admin'))),
                    CHECK((kind='chat' AND crisis_id IS NOT NULL AND parent_id IS NULL AND title IS NULL)
                       OR (kind='question' AND crisis_id IS NULL AND parent_id IS NULL AND title IS NOT NULL)
                       OR (kind='answer' AND crisis_id IS NULL AND parent_id IS NOT NULL AND title IS NULL))
                );
                CREATE INDEX IF NOT EXISTS community_room_idx ON community_entries(crisis_id,created_at)
                    WHERE kind='chat' AND hidden=0;
                CREATE INDEX IF NOT EXISTS community_questions_idx ON community_entries(created_at)
                    WHERE kind='question' AND hidden=0;
                CREATE INDEX IF NOT EXISTS community_answers_idx ON community_entries(parent_id,created_at)
                    WHERE kind='answer' AND hidden=0;
                CREATE TABLE IF NOT EXISTS community_flags (
                    entry_id TEXT NOT NULL REFERENCES community_entries(id), actor_id TEXT NOT NULL,
                    reason TEXT NOT NULL, created_at TEXT NOT NULL, PRIMARY KEY(entry_id,actor_id)
                );
                CREATE TABLE IF NOT EXISTS community_upvotes (
                    entry_id TEXT NOT NULL REFERENCES community_entries(id) ON DELETE CASCADE,
                    user_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (entry_id, user_id)
                );
            """)

    def active_crisis(self, crisis_id: UUID) -> Crisis | None:
        with self.connect() as db:
            row = db.execute("SELECT r.payload,l.expires_at FROM reports r LEFT JOIN official_lifecycle l "
                             "ON l.report_id=r.id WHERE r.id=? AND r.verified=1", (str(crisis_id),)).fetchone()
        if not row:
            return None
        report = Crisis.model_validate_json(row[0])
        return report if active(report, expires_at=row[1]) else None

    def _insert(self, kind: str, author_id: str, body: str, authority: Role, *,
                crisis_id: UUID | None = None, parent_id: UUID | None = None,
                title: str | None = None, official_verified: bool = False) -> CommunityEntry:
        identifier = str(uuid4())
        created_at = datetime.now(timezone.utc).isoformat()
        with self.connect() as db:
            if kind == "answer" and not db.execute("SELECT 1 FROM community_entries WHERE id=? "
                                                        "AND kind='question' AND hidden=0", (str(parent_id),)).fetchone():
                raise LookupError("Question not found")
            db.execute("INSERT INTO community_entries VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                       (identifier, kind, str(crisis_id) if crisis_id else None,
                        str(parent_id) if parent_id else None, author_id, title, body,
                        authority, int(official_verified), 0, created_at))
        return CommunityEntry(id=identifier, kind=kind, crisis_id=crisis_id, parent_id=parent_id,
                              title=title, body=body, authority=authority,
                              official_verified=official_verified, created_at=created_at)

    def add_chat(self, crisis_id: UUID, author_id: str, body: str, authority: Role) -> CommunityEntry:
        return self._insert("chat", author_id, body, authority, crisis_id=crisis_id)

    def add_question(self, author_id: str, title: str, body: str, authority: Role) -> CommunityEntry:
        return self._insert("question", author_id, body, authority, title=title)

    def add_answer(self, question_id: UUID, author_id: str, body: str,
                   authority: Role, official_verified: bool) -> CommunityEntry:
        return self._insert("answer", author_id, body, authority,
                            parent_id=question_id, official_verified=official_verified)

    def room(self, crisis_id: UUID) -> list[CommunityEntry]:
        with self.connect() as db:
            rows = db.execute(f"SELECT {FIELDS} FROM community_entries WHERE kind='chat' AND crisis_id=? "
                              "AND hidden=0 ORDER BY created_at DESC LIMIT 100", (str(crisis_id),)).fetchall()
        return [public_entry(dict(zip(COLUMNS, row))) for row in reversed(rows)]

    def questions(self) -> list[QuestionThread]:
        with self.connect() as db:
            questions = db.execute(f"SELECT {FIELDS} FROM community_entries WHERE kind='question' "
                                   "AND hidden=0 ORDER BY created_at DESC LIMIT 50").fetchall()
            if not questions:
                return []
            ids = [row[0] for row in questions]
            placeholders = ",".join("?" for _ in ids)
            answers = db.execute(f"SELECT {FIELDS} FROM community_entries WHERE kind='answer' "
                                 f"AND hidden=0 AND parent_id IN ({placeholders}) "
                                 "ORDER BY created_at DESC LIMIT 200", ids).fetchall()
            answer_ids = [row[0] for row in answers]
            counts = {}
            if answer_ids:
                answer_placeholders = ",".join("?" for _ in answer_ids)
                counts = dict(db.execute(
                    f"SELECT entry_id,count(*) FROM community_upvotes WHERE entry_id IN ({answer_placeholders}) GROUP BY entry_id",
                    answer_ids,
                ).fetchall())
        grouped: dict[str, list[CommunityEntry]] = {key: [] for key in ids}
        for row in reversed(answers):
            answer = public_entry(dict(zip(COLUMNS, row)))
            answer.upvotes = counts.get(row[0], 0)
            grouped[str(answer.parent_id)].append(answer)
        return [QuestionThread(**public_entry(dict(zip(COLUMNS, row))).model_dump(),
                               answers=grouped[row[0]]) for row in questions]

    def upvote_answer(self, answer_id: UUID, user_id: str) -> int:
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            exists = db.execute(
                "SELECT 1 FROM community_entries WHERE id=? AND kind='answer' AND hidden=0",
                (str(answer_id),),
            ).fetchone()
            if not exists:
                raise LookupError("Answer not found")
            db.execute(
                "INSERT OR IGNORE INTO community_upvotes VALUES (?,?,?)",
                (str(answer_id), user_id, datetime.now(timezone.utc).isoformat()),
            )
            return db.execute(
                "SELECT count(*) FROM community_upvotes WHERE entry_id=?", (str(answer_id),)
            ).fetchone()[0]

    def flag_and_hide(self, entry_id: UUID, actor_id: str, reason: str) -> dict | None:
        with self.connect() as db:
            row = db.execute("SELECT kind,crisis_id FROM community_entries WHERE id=?", (str(entry_id),)).fetchone()
            if not row:
                return None
            db.execute("INSERT OR IGNORE INTO community_flags VALUES (?,?,?,?)",
                       (str(entry_id), actor_id, reason, datetime.now(timezone.utc).isoformat()))
            db.execute("UPDATE community_entries SET hidden=1 WHERE id=?", (str(entry_id),))
        return {"kind": row[0], "crisis_id": row[1]}


class SupabaseCommunityRepository:
    def active_crisis(self, crisis_id: UUID) -> Crisis | None:
        rows = database_request("GET", "incidents", params={"select": "payload,verified,resolved_at,expires_at",
                           "id": f"eq.{crisis_id}", "limit": 1})
        if not rows:
            return None
        report = Crisis.model_validate(rows[0]["payload"])
        return report if active(report, resolved_at=rows[0]["resolved_at"],
                                expires_at=rows[0]["expires_at"]) else None

    def _insert(self, kind: str, author_id: str, body: str, authority: Role, *,
                crisis_id: UUID | None = None, parent_id: UUID | None = None,
                title: str | None = None, official_verified: bool = False) -> CommunityEntry:
        rows = database_request("POST", "community_entries", body={
            "id": str(uuid4()), "kind": kind, "crisis_id": str(crisis_id) if crisis_id else None,
            "parent_id": str(parent_id) if parent_id else None, "author_id": author_id,
            "title": title, "body": body, "authority": authority,
            "official_verified": official_verified})
        return public_entry(rows[0])

    def add_chat(self, crisis_id: UUID, author_id: str, body: str, authority: Role) -> CommunityEntry:
        return self._insert("chat", author_id, body, authority, crisis_id=crisis_id)

    def add_question(self, author_id: str, title: str, body: str, authority: Role) -> CommunityEntry:
        return self._insert("question", author_id, body, authority, title=title)

    def add_answer(self, question_id: UUID, author_id: str, body: str,
                   authority: Role, official_verified: bool) -> CommunityEntry:
        rows = database_request("GET", "community_entries", params={"select": "id", "id": f"eq.{question_id}",
                             "kind": "eq.question", "hidden": "eq.false", "limit": 1})
        if not rows:
            raise LookupError("Question not found")
        return self._insert("answer", author_id, body, authority,
                            parent_id=question_id, official_verified=official_verified)

    def room(self, crisis_id: UUID) -> list[CommunityEntry]:
        rows = database_request("GET", "community_entries", params={"select": FIELDS,
                          "kind": "eq.chat", "crisis_id": f"eq.{crisis_id}", "hidden": "eq.false",
                          "order": "created_at.desc", "limit": 100})
        return [public_entry(row) for row in reversed(rows)]

    def questions(self) -> list[QuestionThread]:
        rows = database_request("GET", "community_entries", params={"select": FIELDS,
                          "kind": "eq.question", "hidden": "eq.false", "order": "created_at.desc", "limit": 50})
        if not rows:
            return []
        keys = ",".join(row["id"] for row in rows)
        answers = database_request("GET", "community_entries", params={"select": FIELDS,
                          "kind": "eq.answer", "hidden": "eq.false", "parent_id": f"in.({keys})",
                          "order": "created_at.desc", "limit": 200})
        counts = {}
        if answers:
            rows_with_counts = database_request("POST", "rpc/community_answer_counts",
                body={"p_ids": [row["id"] for row in answers]})
            counts = {row["entry_id"]: row["upvotes"] for row in rows_with_counts}
        grouped: dict[str, list[CommunityEntry]] = {row["id"]: [] for row in rows}
        for row in reversed(answers):
            answer = public_entry(row)
            answer.upvotes = counts.get(row["id"], 0)
            grouped[row["parent_id"]].append(answer)
        return [QuestionThread(**public_entry(row).model_dump(), answers=grouped[row["id"]]) for row in rows]

    def upvote_answer(self, answer_id: UUID, user_id: str) -> int:
        result = database_request("POST", "rpc/upvote_community_answer",
            body={"p_answer": str(answer_id), "p_user": user_id})
        if result is None:
            raise LookupError("Answer not found")
        return int(result)

    def flag_and_hide(self, entry_id: UUID, actor_id: str, reason: str) -> dict | None:
        return database_request("POST", "rpc/moderate_community_entry", body={
            "p_id": str(entry_id), "p_actor": actor_id, "p_reason": reason})


CommunityRepository = SQLiteCommunityRepository | SupabaseCommunityRepository


@lru_cache
def get_community_repository() -> CommunityRepository:
    if settings.REPORT_STORE == "supabase":
        return SupabaseCommunityRepository()
    return SQLiteCommunityRepository(settings.SQLITE_PATH)
