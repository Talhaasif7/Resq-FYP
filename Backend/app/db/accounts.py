"""Private application store with atomic decisions and an append-only audit trail."""
from datetime import datetime, timezone
from functools import lru_cache
from hashlib import sha256
from time import time
from typing import Protocol

from app.core.config import settings
from app.db.sqlite import SQLiteDatabase
from app.db.supabase import database_request
from app.models.accounts import AccountApplication, AccountDecision, AccountDetails, AccountRecord, IdentityDocument


class AccountConflict(Exception):
    pass


class AccountRepository(Protocol):
    def track_login(self, email: str, action: str) -> bool: ...
    def get(self, user_id: str) -> AccountRecord | None: ...
    def document(self, user_id: str) -> IdentityDocument | None: ...
    def submit(self, user_id: str, email: str, application: AccountApplication) -> AccountRecord: ...
    def pending(self, *, admin: bool) -> list[AccountRecord]: ...
    def decide(self, user_id: str, reviewer_id: str, decision: AccountDecision, *, admin: bool) -> AccountRecord: ...
    def verified_volunteer_ids(self) -> list[str]: ...


class SQLiteAccountRepository(SQLiteDatabase):
    def __init__(self, path: str):
        super().__init__(path)
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS account_applications (
                    user_id TEXT PRIMARY KEY, payload TEXT NOT NULL,
                    status TEXT NOT NULL, submitted_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS account_pending ON account_applications(status, submitted_at);
                CREATE TABLE IF NOT EXISTS account_documents (
                    user_id TEXT PRIMARY KEY REFERENCES account_applications(user_id),
                    payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS account_audit (
                    id INTEGER PRIMARY KEY, user_id TEXT NOT NULL, actor_id TEXT NOT NULL,
                    action TEXT NOT NULL, revision INTEGER NOT NULL, reason TEXT,
                    grant_reviewer INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS login_attempts (
                    identifier TEXT PRIMARY KEY, failures INTEGER NOT NULL DEFAULT 0,
                    locked_until REAL NOT NULL DEFAULT 0
                );
            """)

    def track_login(self, email: str, action: str) -> bool:
        identifier = sha256(email.lower().encode()).hexdigest()
        now = time()
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT failures,locked_until FROM login_attempts WHERE identifier=?", (identifier,)).fetchone()
            failures, locked_until = row or (0, 0)
            if locked_until > now:
                return False
            if locked_until:
                failures = 0
            if action == "success":
                db.execute("DELETE FROM login_attempts WHERE identifier=?", (identifier,))
            elif action == "failure":
                failures += 1
                db.execute("INSERT INTO login_attempts VALUES(?,?,?) ON CONFLICT(identifier) DO UPDATE SET "
                           "failures=excluded.failures,locked_until=excluded.locked_until",
                           (identifier, failures, now + 900 if failures >= 5 else 0))
        return True

    def get(self, user_id: str) -> AccountRecord | None:
        with self.connect() as db:
            row = db.execute("SELECT payload FROM account_applications WHERE user_id=?", (user_id,)).fetchone()
        return AccountRecord.model_validate_json(row[0]) if row else None

    def document(self, user_id: str) -> IdentityDocument | None:
        with self.connect() as db:
            row = db.execute("SELECT payload FROM account_documents WHERE user_id=?", (user_id,)).fetchone()
        return IdentityDocument.model_validate_json(row[0]) if row else None

    def submit(self, user_id: str, email: str, application: AccountApplication) -> AccountRecord:
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT payload FROM account_applications WHERE user_id=?", (user_id,)).fetchone()
            previous = AccountRecord.model_validate_json(row[0]) if row else None
            if previous and previous.status != "rejected":
                raise AccountConflict("This application has already been submitted.")
            record = AccountRecord(user_id=user_id, email=email,
                                   application=AccountDetails.model_validate(application.model_dump(exclude={"document"})), status="pending",
                                   revision=previous.revision + 1 if previous else 1,
                                   submitted_at=datetime.now(timezone.utc).isoformat())
            db.execute("INSERT INTO account_applications VALUES (?, ?, ?, ?) ON CONFLICT(user_id) DO UPDATE SET "
                       "payload=excluded.payload,status=excluded.status,submitted_at=excluded.submitted_at",
                       (user_id, record.model_dump_json(), record.status, record.submitted_at))
            db.execute("DELETE FROM account_documents WHERE user_id=?", (user_id,))
            if application.document:
                db.execute("INSERT INTO account_documents VALUES(?,?)", (user_id, application.document.model_dump_json()))
            db.execute("INSERT INTO account_audit(user_id,actor_id,action,revision,created_at) VALUES (?,?,?,?,?)",
                       (user_id, user_id, "submitted", record.revision, record.submitted_at))
        return record

    def pending(self, *, admin: bool) -> list[AccountRecord]:
        with self.connect() as db:
            rows = db.execute("SELECT payload FROM account_applications WHERE status='pending' "
                              "AND (? OR json_extract(payload,'$.application.role')='citizen') "
                              "ORDER BY submitted_at LIMIT 100", (admin,)).fetchall()
        return [AccountRecord.model_validate_json(row[0]) for row in rows]

    def verified_volunteer_ids(self) -> list[str]:
        """Approved volunteer applications, i.e. KYC-verified volunteers."""
        with self.connect() as db:
            rows = db.execute("SELECT user_id FROM account_applications WHERE status='approved' "
                              "AND json_extract(payload,'$.application.role')='volunteer' LIMIT 2000").fetchall()
        return [row[0] for row in rows]

    def decide(self, user_id: str, reviewer_id: str, decision: AccountDecision, *, admin: bool) -> AccountRecord:
        if user_id == reviewer_id:
            raise AccountConflict("You cannot review your own account.")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT payload FROM account_applications WHERE user_id=?", (user_id,)).fetchone()
            if not row:
                raise AccountConflict("Application not found.")
            record = AccountRecord.model_validate_json(row[0])
            if record.status != "pending" or record.revision != decision.revision:
                raise AccountConflict("This application has changed. Refresh the queue before reviewing.")
            if not admin and (record.application.role == "volunteer" or decision.grant_reviewer):
                raise AccountConflict("Only administrators can approve KYC or grant reviewer access.")
            record.status = decision.decision
            record.decision_reason = decision.reason
            record.reviewed_by = reviewer_id
            record.reviewed_at = datetime.now(timezone.utc).isoformat()
            record.can_review_accounts = decision.grant_reviewer and record.status == "approved"
            db.execute("UPDATE account_applications SET payload=?,status=? WHERE user_id=?",
                       (record.model_dump_json(), record.status, user_id))
            db.execute("INSERT INTO account_audit(user_id,actor_id,action,revision,reason,grant_reviewer,created_at) "
                       "VALUES (?,?,?,?,?,?,?)", (user_id, reviewer_id, record.status, record.revision,
                       decision.reason, record.can_review_accounts, record.reviewed_at))
        return record


class SupabaseAccountRepository:
    def track_login(self, email: str, action: str) -> bool:
        return database_request("POST", "rpc/track_login", body={
            "p_identifier": sha256(email.lower().encode()).hexdigest(), "p_action": action, "p_now": time()}) is True

    def get(self, user_id: str) -> AccountRecord | None:
        rows = database_request("GET", "account_applications", params={"select": "payload", "user_id": f"eq.{user_id}", "limit": 1})
        return AccountRecord.model_validate(rows[0]["payload"]) if rows else None

    def document(self, user_id: str) -> IdentityDocument | None:
        rows = database_request("GET", "account_documents", params={"select": "payload", "user_id": f"eq.{user_id}", "limit": 1})
        return IdentityDocument.model_validate(rows[0]["payload"]) if rows else None

    def submit(self, user_id: str, email: str, application: AccountApplication) -> AccountRecord:
        result = database_request("POST", "rpc/submit_account_application", body={
            "p_user_id": user_id, "p_email": email, "p_application": application.model_dump(exclude={"document"}),
            "p_document": application.document.model_dump() if application.document else None})
        if result is None:
            raise AccountConflict("This application has already been submitted.")
        return AccountRecord.model_validate(result)

    def pending(self, *, admin: bool) -> list[AccountRecord]:
        params = {"select": "payload", "status": "eq.pending", "order": "submitted_at.asc", "limit": 100}
        if not admin:
            params["payload->application->>role"] = "eq.citizen"
        rows = database_request("GET", "account_applications", params=params)
        return [AccountRecord.model_validate(row["payload"]) for row in rows]

    def verified_volunteer_ids(self) -> list[str]:
        rows = database_request("GET", "account_applications", params={
            "select": "user_id", "status": "eq.approved", "payload->application->>role": "eq.volunteer", "limit": 2000})
        return [row["user_id"] for row in rows]

    def decide(self, user_id: str, reviewer_id: str, decision: AccountDecision, *, admin: bool) -> AccountRecord:
        result = database_request("POST", "rpc/review_account_application", body={
            "p_user_id": user_id, "p_reviewer_id": reviewer_id, "p_decision": decision.model_dump(), "p_admin": admin})
        if result is None:
            raise AccountConflict("Application changed or this decision is not permitted. Refresh the queue.")
        return AccountRecord.model_validate(result)


@lru_cache
def get_account_repository() -> AccountRepository:
    return SupabaseAccountRepository() if settings.REPORT_STORE == "supabase" else SQLiteAccountRepository(settings.SQLITE_PATH)
