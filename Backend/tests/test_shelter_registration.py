"""Public shelter registration and verification by KYC-verified volunteers/administrators."""
import pytest

from app.services.auth_provider import CurrentUser, get_current_user
from conftest import approve_account

LAHORE = (31.5204, 74.3587)


def proposal(name="Community Hall Relief Point", position=LAHORE, **extra):
    return {"name": name, "nameUr": "کمیونٹی ہال", "city": "Lahore", "cityUr": "لاہور",
            "address": "Street 4, Gulberg III", "latitude": position[0], "longitude": position[1],
            "capacity": 80, "occupancy": 0, "facilities": ["Water"], **extra}


def act_as(app, user_id, **metadata):
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(id=user_id, app_metadata=metadata)


@pytest.fixture
def verifier(app, accounts):
    approve_account(accounts, "verifier-1")
    return lambda: act_as(app, "verifier-1", role="volunteer", verification_status="verified")


@pytest.fixture(autouse=True)
def quiet_pushes(monkeypatch):
    from app.services import staff_alerts
    calls = []

    async def fake(accounts, notifications, submitter_id):
        calls.append(submitter_id)
    monkeypatch.setattr(staff_alerts, "shelter_submitted", fake)
    return calls


def test_registration_is_hidden_until_verified(client, app, citizen, verifier, quiet_pushes):
    created = client.post("/api/v1/shelters", json=proposal())
    assert created.status_code == 201
    body = created.json()
    assert body["review"]["status"] == "pending" and body["active"] is False
    assert quiet_pushes == [citizen.id]
    assert client.get("/verify/shelters").json() == []
    assert client.get("/verify/shelters/nearby", params={"lat": 31.52, "lng": 74.35}).json()["shelters"] == []
    mine = client.get("/api/v1/shelters/mine").json()
    assert [item["review"]["status"] for item in mine] == ["pending"]

    verifier()
    queue = client.get("/api/v1/shelters/review").json()
    assert [item["name"] for item in queue] == ["Community Hall Relief Point"]
    assert queue[0]["submitted_by_name"] == "Test Citizen"
    decided = client.post(f"/api/v1/shelters/{body['id']}/review",
                          json={"decision": "verified", "note": "Visited, hall is open with water"})
    assert decided.status_code == 200 and decided.json()["active"] is True
    assert decided.json()["review"]["reviewed_by"] == "verifier-1"

    public = client.get("/verify/shelters").json()
    assert [item["name"] for item in public] == ["Community Hall Relief Point"]
    assert "review" not in public[0]  # submitter and reviewer stay private
    nearby = client.get("/verify/shelters/nearby", params={"lat": 31.52, "lng": 74.35}).json()["shelters"]
    assert len(nearby) == 1 and "review" not in nearby[0]
    assert client.get("/api/v1/shelters/review").json() == []
    assert client.post(f"/api/v1/shelters/{body['id']}/review",
                       json={"decision": "rejected", "note": "changing my mind"}).status_code == 409


def test_rejected_shelters_stay_hidden_and_the_submitter_sees_why(client, app, citizen, verifier):
    shelter_id = client.post("/api/v1/shelters", json=proposal()).json()["id"]
    verifier()
    client.post(f"/api/v1/shelters/{shelter_id}/review", json={"decision": "rejected", "note": "No such building"})
    assert client.get("/verify/shelters").json() == []
    act_as(app, citizen.id)
    mine = client.get("/api/v1/shelters/mine").json()[0]
    assert mine["review"]["status"] == "rejected" and mine["review"]["note"] == "No such building"


def test_nobody_verifies_their_own_shelter(client, app, accounts):
    approve_account(accounts, "verifier-2")
    act_as(app, "verifier-2", role="volunteer", verification_status="verified")
    shelter_id = client.post("/api/v1/shelters", json=proposal()).json()["id"]
    assert client.post(f"/api/v1/shelters/{shelter_id}/review",
                       json={"decision": "verified", "note": "My own shelter"}).status_code == 403


def test_citizens_cannot_verify_and_unapproved_users_cannot_register(client, app, accounts, citizen):
    shelter_id = client.post("/api/v1/shelters", json=proposal()).json()["id"]
    assert client.get("/api/v1/shelters/review").status_code == 403
    approve_account(accounts, "citizen-other")
    act_as(app, "citizen-other")
    assert client.post(f"/api/v1/shelters/{shelter_id}/review",
                       json={"decision": "verified", "note": "Looks fine to me"}).status_code == 403
    act_as(app, "not-approved")
    assert client.post("/api/v1/shelters", json=proposal("Another place", (31.6, 74.4))).status_code == 403


def test_duplicate_location_is_rejected(client, citizen):
    assert client.post("/api/v1/shelters", json=proposal()).status_code == 201
    near = (LAHORE[0] + 0.0003, LAHORE[1])  # about 33 m away
    assert client.post("/api/v1/shelters", json=proposal("Same hall again", near)).status_code == 409
    assert client.post("/api/v1/shelters", json=proposal("Different place", (31.60, 74.40))).status_code == 201


def test_submissions_cannot_publish_themselves(client, citizen):
    assert client.post("/api/v1/shelters", json=proposal(active=True)).status_code == 422


def test_admin_created_shelters_are_verified_and_edits_keep_history(client, app):
    act_as(app, "admin-fixture", role="admin")
    record = client.post("/api/v1/admin/shelters", json=proposal() | {"active": True}).json()
    assert record["review"]["status"] == "verified"
    edited = client.post(f"/api/v1/admin/shelters/{record['id']}/occupancy", json={"occupancy": 10}).json()
    assert edited["review"]["status"] == "verified" and edited["occupancy"] == 10
