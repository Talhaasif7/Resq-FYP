import base64
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.db.accounts import AccountConflict, SQLiteAccountRepository
from app.models.accounts import AccountApplication, AccountDecision
from app.services.auth_provider import CurrentUser, get_current_user


def identity(app, *, user_id=None, admin=False, confirmed=True, metadata=None):
    user = CurrentUser(id=user_id or str(uuid4()), email="person@example.com",
                       email_confirmed_at="2026-11-20T00:00:00Z" if confirmed else None,
                       app_metadata={"role": "admin"} if admin else {}, user_metadata=metadata or {})
    app.dependency_overrides[get_current_user] = lambda: user
    return user


def application(role="citizen"):
    result = {"full_name": "Test Citizen", "city": "Lahore", "phone": "+923001234567", "role": role}
    if role == "volunteer":
        result.update(cnic="3520212345671", coverage_area="Lahore Cantt",
                      reason="I can independently verify local flood reports.",
                      document={"media_type": "application/pdf", "data": base64.b64encode(b"%PDF-1.7\nPrivate document").decode()})
    return result


def decision(**kwargs):
    return {"decision": "approved", "revision": 1, "reason": "Identity independently checked", **kwargs}


def approve(accounts, user, *, reviewer=False, role="citizen"):
    accounts.submit(user.id, user.email, AccountApplication.model_validate(application(role)))
    accounts.decide(user.id, "administrator", AccountDecision.model_validate(decision(grant_reviewer=reviewer)), admin=True)


@pytest.mark.parametrize("provider", ["google", "email"])
def test_authenticated_new_accounts_cannot_bypass_approval(app, client, accounts, report_data, provider):
    user = identity(app, metadata={"role": "admin", "account_status": "approved", "verification_status": "verified", "can_review_accounts": True})
    user.app_metadata["provider"] = provider
    assert client.get("/accounts/me").json()["status"] == "unsubmitted"
    assert client.post("/verify/report", json=report_data).status_code == 403
    assert client.post("/verify/sos", json={"latitude": 31.52, "longitude": 74.35}).status_code == 403
    assert client.get("/accounts/review").status_code == 403
    assert client.get("/verify/review").status_code == 403
    assert client.get("/verify/feed").status_code == 200
    assert client.get("/verify/shelters").status_code == 200
    assert accounts.get(user.id) is None


def test_pending_to_approved_requires_independent_authority(app, client, accounts, report_data):
    applicant = identity(app)
    response = client.post("/accounts/application", json=application())
    assert response.status_code == 201
    assert response.json()["status"] == "pending"
    assert client.post("/verify/report", json=report_data).status_code == 403
    assert client.post(f"/accounts/{applicant.id}/decision", json=decision()).status_code == 403
    identity(app, admin=True)
    assert len(client.get("/accounts/review").json()) == 1
    assert client.post(f"/accounts/{applicant.id}/decision", json=decision()).status_code == 200
    assert client.post(f"/accounts/{applicant.id}/decision", json=decision()).status_code == 409
    app.dependency_overrides[get_current_user] = lambda: applicant
    # No new token or browser metadata is needed to observe an approval.
    assert client.get("/accounts/me").json()["status"] == "approved"
    assert client.post("/verify/report", json=report_data).status_code == 201
    assert client.get("/verify/feed").json() == []
    assert client.get("/verify/review").status_code == 403
    assert client.get("/accounts/review").status_code == 403
    assert client.post("/accounts/application", json=application("volunteer")).status_code == 409
    assert SQLiteAccountRepository(accounts.path).get(applicant.id).status == "approved"
    with accounts.connect() as db:
        assert db.execute("SELECT action FROM account_audit WHERE user_id=? ORDER BY id", (applicant.id,)).fetchall() == [("submitted",), ("approved",)]


def test_email_confirmation_is_required_before_application(app, client):
    identity(app, confirmed=False)
    assert client.post("/accounts/application", json=application()).status_code == 403


@pytest.mark.parametrize("change", [{"phone": "03001234567"}, {"city": " "}, {"status": "approved"}, {"role": "admin"}, {"can_review_accounts": True}])
def test_application_rejects_missing_details_and_privilege_fields(app, client, change):
    identity(app)
    assert client.post("/accounts/application", json={**application(), **change}).status_code == 422


def test_only_admin_can_approve_kyc_or_delegate_reviewers(app, client, accounts):
    volunteer = identity(app)
    assert client.post("/accounts/application", json=application("volunteer")).status_code == 201
    assert client.get("/verify/review").status_code == 403
    reviewer = identity(app)
    approve(accounts, reviewer, reviewer=True)
    assert client.get("/accounts/review").json() == []  # CNIC not exposed to peers.
    assert client.get(f"/accounts/{volunteer.id}/document").status_code == 403
    assert client.post(f"/accounts/{volunteer.id}/decision", json=decision()).status_code == 403
    assert client.post(f"/accounts/{volunteer.id}/decision", json=decision(grant_reviewer=True)).status_code == 403
    identity(app, admin=True)
    queue = client.get("/accounts/review")
    assert queue.headers["cache-control"] == "no-store"
    assert queue.json()[0]["application"]["cnic"] == "3520212345671"
    assert "document" not in queue.json()[0]["application"]
    # Identity files never enter the frequently-read profile or audit payloads.
    with accounts.connect() as db:
        payload = db.execute("SELECT payload FROM account_applications WHERE user_id=?", (volunteer.id,)).fetchone()[0]
        assert '"document"' not in payload
        assert db.execute("SELECT count(*) FROM account_documents WHERE user_id=?", (volunteer.id,)).fetchone()[0] == 1
    document = client.get(f"/accounts/{volunteer.id}/document")
    assert document.status_code == 200 and document.headers["cache-control"] == "no-store"
    assert client.post(f"/accounts/{volunteer.id}/decision", json=decision()).status_code == 200
    app.dependency_overrides[get_current_user] = lambda: volunteer
    view = client.get("/accounts/me").json()
    assert view["verification_status"] == "verified"
    assert "cnic" not in view and "document" not in view
    assert client.get("/verify/review").status_code == 200


def test_authorized_existing_member_can_approve_citizens(app, client, accounts):
    applicant = identity(app)
    client.post("/accounts/application", json=application())
    reviewer = identity(app)
    approve(accounts, reviewer, reviewer=True)
    assert client.get("/accounts/review").json()[0]["user_id"] == applicant.id
    assert client.post(f"/accounts/{applicant.id}/decision", json=decision()).status_code == 200
    assert not accounts.get(applicant.id).can_review_accounts


def test_even_admin_cannot_self_approve(app, client, accounts):
    applicant = identity(app)
    client.post("/accounts/application", json=application())
    applicant.app_metadata["role"] = "admin"
    assert client.get("/accounts/review").json() == []
    assert client.post(f"/accounts/{applicant.id}/decision", json=decision()).status_code == 409
    assert accounts.get(applicant.id).status == "pending"


def test_rejection_reason_and_resubmission_have_revisions(app, client, accounts):
    applicant = identity(app)
    client.post("/accounts/application", json=application())
    identity(app, admin=True)
    assert client.post(f"/accounts/{applicant.id}/decision", json=decision(decision="rejected", reason="Contact number could not be verified")).status_code == 200
    app.dependency_overrides[get_current_user] = lambda: applicant
    assert client.get("/accounts/me").json()["decision_reason"] == "Contact number could not be verified"
    assert client.post("/accounts/application", json=application()).json()["revision"] == 2
    identity(app, admin=True)
    assert client.post(f"/accounts/{applicant.id}/decision", json=decision()).status_code == 409
    assert client.post(f"/accounts/{applicant.id}/decision", json=decision(revision=2)).status_code == 200


def test_concurrent_approval_is_atomic(accounts):
    user_id = str(uuid4())
    accounts.submit(user_id, "person@example.com", AccountApplication.model_validate(application()))
    def review(_):
        try:
            accounts.decide(user_id, "admin", AccountDecision.model_validate(decision()), admin=True)
            return "approved"
        except AccountConflict:
            return "conflict"
    with ThreadPoolExecutor(max_workers=5) as pool:
        assert list(pool.map(review, range(5))).count("approved") == 1
    with accounts.connect() as db:
        assert db.execute("SELECT count(*) FROM account_audit WHERE action='approved'").fetchone()[0] == 1


def test_invalid_or_missing_kyc_is_rejected(app, client):
    identity(app)
    payload = application("volunteer")
    payload.pop("document")
    assert client.post("/accounts/application", json=payload).status_code == 422
    payload = application("volunteer")
    payload["document"]["data"] = base64.b64encode(b"<script>not a PDF</script>").decode()
    assert client.post("/accounts/application", json=payload).status_code == 422


def test_password_login_locks_after_five_failures_and_recovers(client, accounts, monkeypatch):
    from app.api import auth
    from app.db import accounts as store
    now = 1_000_000
    monkeypatch.setattr(store, "time", lambda: now)
    calls = []
    def fail(*args, **kwargs):
        calls.append(1)
        raise HTTPException(401, "Incorrect email or password.")
    monkeypatch.setattr(auth, "auth_request", fail)
    data = {"email": "person@example.com", "password": "wrong-password"}
    for _ in range(5):
        assert client.post("/auth/login", json=data).status_code == 401
    assert client.post("/auth/login", json=data).status_code == 429
    assert len(calls) == 5
    now += 901
    assert client.post("/auth/login", json=data).status_code == 401
    assert len(calls) == 6


def test_email_code_verifies_identity_without_approving_account(client, accounts, monkeypatch):
    from app.api import auth
    from test_google_auth import provider_session
    def verify(method, path, **kwargs):
        assert (method, path) == ("POST", "verify")
        assert kwargs["body"] == {"email": "person@example.com", "token": "123456", "type": "email"}
        return provider_session()
    monkeypatch.setattr(auth, "auth_request", verify)
    response = client.post("/auth/verify-email", json={"email": "person@example.com", "code": "123456"})
    assert response.status_code == 200
    assert "private-" not in response.text
    assert accounts.get("google-user") is None
    assert isinstance(response.json()["session"]["expires_at"], int)


def test_operator_admin_uuid_is_authoritative_but_editable_claim_is_not(app, client, monkeypatch):
    from app.core.config import settings
    user = identity(app, metadata={"role": "admin"})
    assert not client.get("/accounts/me").json()["is_admin"]
    monkeypatch.setattr(settings, "ACCOUNT_ADMIN_USER_IDS", [user.id])
    view = client.get("/accounts/me").json()
    assert view["is_admin"] and view["can_review_accounts"] and view["status"] == "approved"
    assert client.get("/accounts/review").status_code == 200


def test_duplicate_signup_has_a_clear_error(client, monkeypatch):
    from app.api import auth
    monkeypatch.setattr(auth, "auth_request", lambda *args, **kwargs: {"identities": []})
    response = client.post("/auth/signup", json={"email": "person@example.com", "password": "safe-password-123",
        "name": "Test Citizen", "city": "Lahore", "role": "citizen", "phone": "+923001234567"})
    assert response.status_code == 409
    assert "already exists" in response.json()["detail"]


def test_kyc_data_and_review_require_authentication(client):
    assert client.get("/accounts/me").status_code == 401
    assert client.get("/accounts/review").status_code == 401
    assert client.get(f"/accounts/{uuid4()}/document").status_code == 401
    assert client.post("/accounts/application", json=application()).status_code == 401
