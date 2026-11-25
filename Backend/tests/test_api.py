from concurrent.futures import ThreadPoolExecutor

import pytest

from app.db.reports import DuplicateVoteError, SQLiteReportRepository
from app.models.reports import Crisis
from app.services.auth_provider import get_current_user


def test_public_feed_is_empty_and_contains_no_sample_emergencies(client):
    assert client.get("/verify/feed").json() == []
    assert client.get("/verify/shelters").json() == []


@pytest.mark.parametrize("endpoint,payload", [("report", {}), ("vote", {}), ("sos", {})])
def test_mutations_require_authentication(client, endpoint, payload):
    assert client.post(f"/verify/{endpoint}", json=payload).status_code == 401


def test_client_metadata_cannot_grant_moderation(client, citizen):
    assert client.get("/verify/review").status_code == 403


def test_report_persists_and_waits_for_independent_review(client, citizen, repository, report_data, monkeypatch):
    from app.services.verification import verification_engine
    monkeypatch.setattr(verification_engine, "_load_models", lambda: pytest.fail("Request must not load models"))
    response = client.post("/verify/report", json=report_data)
    assert response.status_code == 201, response.text
    result = response.json()
    assert 0 <= result["verification"]["ai_trust_rating"] <= 100
    assert not result["verification"]["should_broadcast"]
    assert result["verification"]["mode"] == "heuristic"
    assert result["new_report"]["severity"] == "moderate"  # Not derived from credibility.
    assert client.get("/verify/feed").json() == []
    reloaded = SQLiteReportRepository(repository.path)
    assert reloaded.list_reports(review=True)[0].id == result["new_report"]["id"]


@pytest.mark.parametrize("changes", [
    {"latitude": 0}, {"longitude": 180}, {"category": "anything"}, {"title": " "},
    {"description": "too short"}, {"reporter_trust_score": 100}, {"has_image": True}, {"severity": "fake"},
])
def test_invalid_and_privilege_spoofed_reports_are_rejected(client, citizen, report_data, changes):
    assert client.post("/verify/report", json={**report_data, **changes}).status_code == 422


def stored_report(repository, report_data, reporter_id="citizen-1"):
    from uuid import uuid4
    return repository.save_report(Crisis(id=str(uuid4()), title=report_data["title"], titleUr=report_data["title"],
        location=report_data["location"], locationUr=report_data["location"], category="floods", severity="high",
        trustScore=55, latitude=34.77, longitude=72.36), reporter_id)


def test_moderation_publishes_and_notifies_connected_clients(client, volunteer, repository, report_data):
    report = stored_report(repository, report_data)
    with client.websocket_connect("/verify/stream") as websocket:
        assert websocket.receive_json() == {"type": "connected"}
        response = client.post("/verify/vote", json={"report_id": report.id, "action": "upvote"})
        assert response.status_code == 200
        assert response.json()["verified"]
        assert websocket.receive_json() == {"type": "feed_updated"}
    assert client.get("/verify/feed").json()[0]["id"] == report.id
    assert client.post("/verify/vote", json={"report_id": report.id, "action": "upvote"}).status_code == 409


def test_self_review_and_invalid_vote_are_rejected(client, volunteer, repository, report_data):
    report = stored_report(repository, report_data, volunteer.id)
    assert client.post("/verify/vote", json={"report_id": report.id, "action": "upvote"}).status_code == 400
    assert client.post("/verify/vote", json={"report_id": report.id, "action": "promote"}).status_code == 422


def test_duplicate_votes_are_atomic_under_concurrency(repository, report_data):
    report = stored_report(repository, report_data)
    def cast(_):
        try:
            repository.vote(report.id, "volunteer-1", "upvote")
            return "ok"
        except DuplicateVoteError:
            return "duplicate"
    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(cast, range(5)))
    assert results.count("ok") == 1
    assert results.count("duplicate") == 4


def test_sos_acknowledges_recording_without_claiming_dispatch(client, citizen):
    response = client.post("/verify/sos", json={"latitude": 31.52, "longitude": 74.35})
    assert response.status_code == 202
    assert response.json()["dispatched"] is False
    assert response.json()["status"] == "active"


def test_reset_uses_the_supplied_bearer_token(client, citizen, monkeypatch):
    from app.api import auth
    calls = []
    monkeypatch.setattr(auth, "auth_request", lambda *args, **kwargs: calls.append((args, kwargs)) or {})
    response = client.post("/auth/reset-password", json={"new_password": "new-password-123"}, headers={"Authorization": "Bearer recovery-token"})
    assert response.status_code == 200
    assert calls[0][1]["token"] == "recovery-token"
    assert calls[0][1]["body"] == {"password": "new-password-123"}


def test_reset_requires_authentication(client):
    assert client.post("/auth/reset-password", json={"new_password": "new-password-123"}).status_code == 401


def test_internal_errors_are_sanitized(client, repository, monkeypatch):
    def fail(**kwargs):
        raise RuntimeError("secret-private-database-credential")
    monkeypatch.setattr(repository, "list_reports", fail)
    response = client.get("/verify/feed")
    assert response.status_code == 503
    assert "secret" not in response.text


def test_cors_rejects_unknown_origins(client):
    response = client.options("/verify/feed", headers={"Origin": "https://untrusted.example", "Access-Control-Request-Method": "GET"})
    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers


def test_production_config_rejects_sqlite():
    from app.core.config import Settings
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        Settings(_env_file=None, ENVIRONMENT="production", REPORT_STORE="sqlite")


def test_signup_preserves_password_whitespace(client, monkeypatch):
    from app.api import auth
    calls = []
    monkeypatch.setattr(auth, "auth_request", lambda *args, **kwargs: calls.append(kwargs) or {})
    response = client.post("/auth/signup", json={"email": "citizen@example.com", "password": "  secure-password  ",
                                               "name": " Citizen ", "city": " Lahore ", "role": "citizen", "phone": "+923001234567"})
    assert response.status_code == 201
    assert calls[0]["body"]["password"] == "  secure-password  "
    assert calls[0]["body"]["data"]["full_name"] == "Citizen"
