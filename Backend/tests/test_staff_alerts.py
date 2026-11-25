import pytest

from app.services import staff_alerts
from app.services.auth_provider import CurrentUser, get_current_user
from conftest import approve_account


@pytest.fixture
def pushes(monkeypatch):
    from app.services.push import web_push
    calls = []

    async def fake_notify(repository, message, user_ids, client=None):
        calls.append((message, list(user_ids)))
        return len(user_ids)
    monkeypatch.setattr(web_push, "notify", fake_notify)
    monkeypatch.setattr(staff_alerts, "_last_sent", {})
    return calls


def make_volunteer(accounts, user_id):
    from app.models.accounts import AccountApplication, AccountDecision, IdentityDocument
    import base64
    document = IdentityDocument(media_type="image/png", data=base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 32).decode())
    accounts.submit(user_id, f"{user_id}@example.com", AccountApplication(
        full_name="Verified Helper", city="Lahore", phone="+923001112233", role="volunteer", cnic="3520212345671",
        coverage_area="Lahore", reason="I am a trained responder in my area.", document=document))
    accounts.decide(user_id, "admin-1", AccountDecision(decision="approved", revision=1, reason="KYC documents checked"),
                    admin=True)


def test_new_report_alerts_verified_volunteers_once_per_cooldown(client, citizen, accounts, report_data, pushes):
    make_volunteer(accounts, "volunteer-a")
    make_volunteer(accounts, "volunteer-b")
    assert client.post("/verify/report", json=report_data).status_code == 201
    assert client.post("/verify/report", json=report_data).status_code == 201
    assert len(pushes) == 1
    message, recipients = pushes[0]
    assert recipients == ["volunteer-a", "volunteer-b"]
    assert message["url"] == "/verification" and "Mingora" not in str(message)


def test_review_alert_escalates_to_admins_when_no_volunteers(client, citizen, report_data, pushes, monkeypatch):
    monkeypatch.setattr("app.core.config.settings.ACCOUNT_ADMIN_USER_IDS", ["admin-7"])
    client.post("/verify/report", json=report_data)
    assert pushes[0][1] == ["admin-7"]


def test_reporter_never_receives_their_own_review_alert(accounts, pushes):
    import asyncio
    make_volunteer(accounts, "only-volunteer")
    recipients, escalated = staff_alerts.review_recipients(accounts, "only-volunteer")
    assert recipients == [] and escalated
    asyncio.run(staff_alerts.report_awaiting_review(accounts, None, "only-volunteer", False))
    assert pushes == []


def test_volunteer_application_alerts_admins_only(client, app, accounts, pushes, monkeypatch):
    import base64
    monkeypatch.setattr("app.core.config.settings.ACCOUNT_ADMIN_USER_IDS", ["admin-7"])
    make_volunteer(accounts, "existing-volunteer")
    user = CurrentUser(id="applicant", email="applicant@example.com", email_confirmed_at="2026-11-01T00:00:00Z")
    app.dependency_overrides[get_current_user] = lambda: user
    document = {"media_type": "image/png", "data": base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 32).decode()}
    response = client.post("/accounts/application", json={
        "full_name": "New Volunteer", "city": "Lahore", "phone": "+923004445566", "role": "volunteer",
        "cnic": "3520298765431", "coverage_area": "Model Town", "reason": "I want to help my community in floods.",
        "document": document})
    assert response.status_code == 201
    message, recipients = pushes[0]
    assert recipients == ["admin-7"] and message["url"] == "/account-review"
    assert "New Volunteer" not in str(message)


def test_citizen_application_alerts_admins_and_verified_volunteers(client, app, accounts, pushes, monkeypatch):
    monkeypatch.setattr("app.core.config.settings.ACCOUNT_ADMIN_USER_IDS", ["admin-7"])
    make_volunteer(accounts, "existing-volunteer")
    user = CurrentUser(id="citizen-new", email="new@example.com", email_confirmed_at="2026-11-01T00:00:00Z")
    app.dependency_overrides[get_current_user] = lambda: user
    assert client.post("/accounts/application", json={
        "full_name": "New Citizen", "city": "Lahore", "phone": "+923004445567", "role": "citizen"}).status_code == 201
    assert pushes[0][1] == ["admin-7", "existing-volunteer"]
