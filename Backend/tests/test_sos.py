import asyncio

import pytest

from app.services.auth_provider import CurrentUser, get_current_user
from conftest import approve_account

LAHORE = {"latitude": 31.52, "longitude": 74.35}


def act_as(app, user_id, **metadata):
    user = CurrentUser(id=user_id, app_metadata=metadata)
    app.dependency_overrides[get_current_user] = lambda: user
    return user


@pytest.fixture
def responder(app, accounts):
    from app.models.accounts import AccountApplication, AccountDecision, IdentityDocument
    import base64
    document = IdentityDocument(media_type="image/png",
                                data=base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 64).decode())
    accounts.submit("responder-1", "helper@example.com", AccountApplication(
        full_name="Ayesha Responder", city="Lahore", phone="+923001112233", role="volunteer", cnic="3520212345671",
        coverage_area="Gulberg, Lahore", reason="Trained first aider helping my neighbourhood.", document=document))
    accounts.decide("responder-1", "admin-1", AccountDecision(decision="approved", revision=1,
                                                               reason="KYC documents checked"), admin=True)
    return "responder-1"


def test_sos_lifecycle_from_sender_to_responder(client, app, citizen, responder):
    sent = client.post("/verify/sos", json={**LAHORE, "accuracy_m": 12})
    assert sent.status_code == 202
    receipt = sent.json()
    assert receipt["status"] == "active" and receipt["dispatched"] is False and receipt["responders_alerted"] == 1
    assert "1122" in receipt["message"]

    mine = client.get("/verify/sos/active").json()
    assert mine["id"] == receipt["id"] and mine["accuracy_m"] == 12

    # A second tap refreshes the same open signal instead of creating another.
    again = client.post("/verify/sos", json={"latitude": 31.53, "longitude": 74.36})
    assert again.json()["id"] == receipt["id"]

    act_as(app, responder, role="volunteer", verification_status="verified")
    queue = client.get("/api/v1/responders/sos").json()
    assert len(queue) == 1
    item = queue[0]
    assert item["requester_name"] == "Test Citizen" and item["requester_phone"] == "+923001234567"
    assert (item["latitude"], item["longitude"]) == (31.53, 74.36)

    acknowledged = client.post(f"/api/v1/responders/sos/{receipt['id']}/acknowledge")
    assert acknowledged.status_code == 200 and acknowledged.json()["status"] == "acknowledged"
    assert client.post(f"/api/v1/responders/sos/{receipt['id']}/acknowledge").status_code == 409
    assert client.get("/api/v1/responders/sos").json()[0]["acknowledged_by"] == "Ayesha Responder"

    assert client.post(f"/api/v1/responders/sos/{receipt['id']}/resolve").json()["status"] == "resolved"
    assert client.get("/api/v1/responders/sos").json() == []


def test_sender_updates_location_and_cancels(client, app, citizen):
    signal = client.post("/verify/sos", json={**LAHORE, "location_source": "last_known"}).json()
    assert client.get("/verify/sos/active").json()["location_source"] == "last_known"

    updated = client.post(f"/verify/sos/{signal['id']}/location", json={"latitude": 31.6, "longitude": 74.4, "accuracy_m": 5})
    assert updated.status_code == 200 and updated.json()["location_source"] == "gps"

    cancelled = client.post(f"/verify/sos/{signal['id']}/cancel")
    assert cancelled.json()["status"] == "cancelled"
    assert client.get("/verify/sos/active").json() is None
    assert client.post(f"/verify/sos/{signal['id']}/cancel").status_code == 409
    assert client.post(f"/verify/sos/{signal['id']}/location", json=LAHORE).status_code == 404

    # After cancelling, a new emergency creates a new signal.
    assert client.post("/verify/sos", json=LAHORE).json()["id"] != signal["id"]


def test_other_users_cannot_touch_someone_elses_sos(client, app, accounts, citizen):
    signal = client.post("/verify/sos", json=LAHORE).json()
    approve_account(accounts, "citizen-2")
    act_as(app, "citizen-2")
    assert client.post(f"/verify/sos/{signal['id']}/cancel").status_code == 404
    assert client.post(f"/verify/sos/{signal['id']}/location", json=LAHORE).status_code == 404
    assert client.get("/verify/sos/active").json() is None
    assert client.get("/api/v1/responders/sos").status_code == 403
    assert client.post(f"/api/v1/responders/sos/{signal['id']}/acknowledge").status_code == 403


def test_unapproved_users_cannot_send_sos(client, app):
    act_as(app, "unapproved")
    assert client.post("/verify/sos", json=LAHORE).status_code == 403


@pytest.mark.parametrize("payload", [{"latitude": 51.5, "longitude": -0.1}, {**LAHORE, "location_source": "guess"},
                                     {**LAHORE, "accuracy_m": -1}, {**LAHORE, "note": "extra"}])
def test_sos_input_validation(client, citizen, payload):
    assert client.post("/verify/sos", json=payload).status_code == 422


def test_new_sos_pushes_to_responders_but_not_the_sender(client, app, citizen, responder, monkeypatch):
    from app.api import sos
    from app.services.push import web_push
    calls = []

    async def fake_notify(repository, message, user_ids):
        calls.append((message, user_ids))
        return len(user_ids)
    monkeypatch.setattr(web_push, "notify", fake_notify)
    monkeypatch.setattr("app.core.config.settings.ACCOUNT_ADMIN_USER_IDS", ["admin-9", citizen.id])

    client.post("/verify/sos", json=LAHORE)
    client.post("/verify/sos", json=LAHORE)  # a refresh must not re-alert everyone

    async def settle():
        await asyncio.gather(*sos._background)
    asyncio.run(settle()) if sos._background else None
    assert len(calls) == 1
    message, user_ids = calls[0]
    assert user_ids == ["admin-9", responder]
    assert message["url"] == "/responders/sos" and message["en"]["title"] == "SOS: someone needs help near Lahore"
    assert "Test Citizen" not in str(message)  # lock screens show no names


def test_expired_open_signal_does_not_block_a_new_one(repository):
    from datetime import datetime, timedelta, timezone
    from app.db.sos import SQLiteSOSRepository
    from app.models.sos import SOSInput
    store = SQLiteSOSRepository(repository.path)
    old, _ = store.create_or_refresh("person", SOSInput(**LAHORE))
    with store.connect() as db:
        db.execute("UPDATE sos_signals SET created_at=? WHERE id=?",
                   ((datetime.now(timezone.utc) - timedelta(hours=25)).isoformat(), old["id"]))
    assert store.open_for_user("person") is None and store.open_signals() == []
    new, created = store.create_or_refresh("person", SOSInput(**LAHORE))
    assert created and new["id"] != old["id"]


def test_supabase_sos_falls_back_to_legacy_schema_before_migration_12(monkeypatch):
    import httpx
    from app.db import sos as sos_db
    from app.models.sos import SOSInput
    calls = []

    def fake_request(method, resource, *, body=None, params=None, prefer="return=representation"):
        calls.append((method, resource, body))
        if method == "POST" and body and set(body) == {"id", "user_id", "latitude", "longitude"}:
            return []
        request = httpx.Request(method, "https://example.supabase.co/rest/v1/sos_signals")
        raise httpx.HTTPStatusError("missing column", request=request, response=httpx.Response(400, request=request))
    monkeypatch.setattr(sos_db, "database_request", fake_request)
    row, created = sos_db.SupabaseSOSRepository().create_or_refresh("person", SOSInput(**LAHORE))
    assert created and row["status"] == "active"
    assert calls[-1][2] == {"id": row["id"], "user_id": "person", **LAHORE}
