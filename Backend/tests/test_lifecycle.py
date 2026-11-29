"""Crisis lifecycle, categories, hazard size, decision notices, regional alerts and statistics."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from app.models.reports import Crisis
from app.services.auth_provider import CurrentUser, get_current_user
from conftest import approve_account


def report(category="fire", **changes):
    values = dict(id=str(uuid4()), title="Fire in a market building", titleUr="مارکیٹ میں آگ",
                  description="Smoke from the third floor of the market building on Mall Road.",
                  location="Mall Road, Lahore", locationUr="مال روڈ، لاہور", category=category, severity="high",
                  trustScore=70, latitude=31.56, longitude=74.32)
    return Crisis(**(values | changes))


def act_as(app, user_id, **metadata):
    user = CurrentUser(id=user_id, app_metadata=metadata)
    app.dependency_overrides[get_current_user] = lambda: user
    return user


@pytest.mark.parametrize("category", ["fire", "protest", "roadblock", "landslide", "smog", "heatwave", "other"])
def test_new_categories_can_be_reported(client, citizen, report_data, category):
    response = client.post("/verify/report", json=report_data | {"category": category})
    assert response.status_code == 201 and response.json()["new_report"]["category"] == category


def test_verification_sets_active_period_and_reviewer_radius(client, app, repository, volunteer):
    item = report("fire")
    repository.save_report(item, "reporter")
    verified = client.post("/verify/vote", json={"report_id": item.id, "action": "upvote", "hazard_radius_m": 250}).json()
    assert verified["hazardRadiusM"] == 250
    hours = (datetime.fromisoformat(verified["expiresAt"]) - datetime.now(timezone.utc)).total_seconds() / 3600
    assert 11.9 < hours <= 12  # fire: 12 hours
    feed = client.get("/verify/feed").json()
    assert feed[0]["id"] == item.id and feed[0]["expiresAt"]


def test_default_radius_follows_category(client, repository, volunteer):
    item = report("earthquakes")
    repository.save_report(item, "reporter")
    assert client.post("/verify/vote", json={"report_id": item.id, "action": "upvote"}).json()["hazardRadiusM"] == 1000


@pytest.mark.parametrize("radius", [10, 20000])
def test_radius_is_bounded(client, repository, volunteer, radius):
    item = report()
    repository.save_report(item, "reporter")
    assert client.post("/verify/vote", json={"report_id": item.id, "action": "upvote",
                                             "hazard_radius_m": radius}).status_code == 422


def test_expired_crisis_leaves_the_feed(client, repository, volunteer):
    item = report()
    repository.save_report(item, "reporter")
    client.post("/verify/vote", json={"report_id": item.id, "action": "upvote"})
    with repository.connect() as db:
        db.execute("UPDATE incident_lifecycle SET expires_at=? WHERE report_id=?",
                   ((datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat(), item.id))
    assert client.get("/verify/feed").json() == []


def test_moderators_resolve_and_extend_crises(client, app, repository, volunteer):
    item = report()
    repository.save_report(item, "reporter")
    client.post("/verify/vote", json={"report_id": item.id, "action": "upvote"})
    extended = client.post(f"/verify/incidents/{item.id}/extend", json={"hours": 24}).json()
    assert (datetime.fromisoformat(extended["expiresAt"]) - datetime.now(timezone.utc)).total_seconds() > 35 * 3600

    assert client.post(f"/verify/incidents/{item.id}/resolve", json={"note": "Fire brigade put it out"}).status_code == 200
    assert client.get("/verify/feed").json() == []
    assert client.post(f"/verify/incidents/{item.id}/resolve", json={"note": "again, already done"}).status_code == 409
    assert client.post(f"/verify/incidents/{item.id}/extend", json={"hours": 2}).status_code == 409


def test_citizens_cannot_end_crises_and_official_alerts_need_an_admin(client, app, accounts, repository, volunteer):
    official = report(source="official", verified=True, status="verified")
    repository.save_report(official, "official-feed")
    assert client.post(f"/verify/incidents/{official.id}/resolve", json={"note": "Looks finished"}).status_code == 403
    approve_account(accounts, "plain-citizen")
    act_as(app, "plain-citizen")
    assert client.post(f"/verify/incidents/{official.id}/resolve", json={"note": "Looks finished"}).status_code == 403
    act_as(app, "admin-fixture", role="admin")
    assert client.post(f"/verify/incidents/{official.id}/resolve", json={"note": "Agency lifted it"}).status_code == 200


def test_trust_statistics_use_real_outcomes(client, repository, volunteer):
    good, bad, waiting = report(), report(aiFlagged=True, trustScore=30, status="suspicious"), report()
    for item in (good, bad, waiting):
        repository.save_report(item, "reporter")
    client.post("/verify/vote", json={"report_id": good.id, "action": "upvote"})
    client.post("/verify/vote", json={"report_id": bad.id, "action": "downvote"})
    stats = client.get("/verify/stats").json()
    assert (stats["submitted"], stats["verified"], stats["rejected"], stats["awaiting_review"]) == (3, 1, 1, 1)
    assert stats["flagged_by_ai"] == 1 and stats["ai_agreement"] == 1.0
    assert stats["average_score_verified"] == 70.0 and stats["average_score_rejected"] == 30.0
    assert stats["median_review_minutes"] is not None and stats["active_now"] == 1


def test_submission_records_ai_flag(client, citizen, report_data, monkeypatch):
    from app.services import verification
    monkeypatch.setattr(verification.verification_engine, "verify_report",
                        lambda **kwargs: {"mode": "heuristic", "ai_trust_rating": 20, "tier": "Flagged",
                                          "should_broadcast": False, "flags": [], "recommendation": "x",
                                          "analysis": {key: {"score": 20} for key in
                                                       ("linguistic", "nlp", "historical", "consistency")}})
    created = client.post("/verify/report", json=report_data).json()["new_report"]
    assert created["status"] == "suspicious" and created["aiFlagged"] is True


def test_applicant_is_emailed_and_pushed_the_decision(client, app, accounts, monkeypatch):
    from app.services import account_notices
    from app.services.push import web_push
    from app.models.accounts import AccountApplication
    sent, pushed = [], []
    monkeypatch.setattr(account_notices, "send_email", lambda *args: sent.append(args) or True)

    async def fake_notify(repository, message, user_ids, client=None):
        pushed.append((message, user_ids))
        return 1
    monkeypatch.setattr(web_push, "notify", fake_notify)
    applicant = str(uuid4())
    accounts.submit(applicant, "applicant@example.com", AccountApplication(
        full_name="New Applicant", city="Lahore", phone="+923001110000", role="citizen"))
    act_as(app, "admin-fixture", role="admin")
    response = client.post(f"/accounts/{applicant}/decision", json={
        "decision": "rejected", "revision": 1, "reason": "Phone number could not be confirmed"})
    assert response.status_code == 200
    assert sent == [("applicant@example.com", False, False, "Phone number could not be confirmed")]
    message, user_ids = pushed[0]
    assert user_ids == [applicant] and message["url"] == "/account-approval"
    assert "Phone number could not be confirmed" in message["en"]["body"]


def test_decision_text_is_bilingual():
    from app.services.account_notices import decision_text
    text = decision_text(True, True, None)
    assert "approved" in text["en"] and "منظور" in text["ur"]


def test_applicants_can_register_a_device_before_approval(client, app):
    from test_alert_broadcast import browser_subscription
    act_as(app, "not-yet-approved")
    subscription, _, _ = browser_subscription()
    assert client.post("/notifications/device", json={"subscription": subscription}).status_code == 204


def test_device_area_is_rounded_and_alerts_are_regional(client, citizen, repository):
    from app.db.notifications import SQLiteNotificationRepository
    from app.services.push import in_alert_area
    from test_alert_broadcast import browser_subscription
    subscription, _, _ = browser_subscription()
    assert client.post("/notifications/device", json={"subscription": subscription, "area": {
        "latitude": 31.520123, "longitude": 74.358765, "radius_km": 50}}).status_code == 204
    device = SQLiteNotificationRepository(repository.path).devices()[0]
    assert (device["latitude"], device["longitude"], device["radius_km"]) == (31.52, 74.36, 50)
    lahore, karachi = {"latitude": 31.55, "longitude": 74.34}, {"latitude": 24.86, "longitude": 67.01}
    assert in_alert_area(device, lahore) and not in_alert_area(device, karachi)
    assert in_alert_area({"token": "x", "language": "en"}, karachi)  # no area chosen: nationwide


def test_push_worker_skips_devices_outside_their_area(monkeypatch, repository):
    import asyncio
    import json
    import httpx
    from test_alert_broadcast import browser_subscription, configured_web_push
    from app.db.notifications import SQLiteNotificationRepository
    provider, _ = configured_web_push(monkeypatch)
    store = SQLiteNotificationRepository(repository.path)
    near, _, _ = browser_subscription("https://fcm.googleapis.com/fcm/send/lahore-device")
    far, _, _ = browser_subscription("https://fcm.googleapis.com/fcm/send/karachi-device")
    store.register("a", json.dumps({"endpoint": near["endpoint"], "keys": near["keys"]}), "en",
                   {"latitude": 31.52, "longitude": 74.35, "radius_km": 50})
    store.register("b", json.dumps({"endpoint": far["endpoint"], "keys": far["keys"]}), "en",
                   {"latitude": 24.86, "longitude": 67.01, "radius_km": 50})
    repository.save_report(report(verified=True, status="verified"), "reporter")
    hits = []

    def handle(request):
        hits.append(str(request.url))
        return httpx.Response(201)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            task = asyncio.create_task(provider.run(store))
            await asyncio.sleep(0.3)
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
    original = httpx.AsyncClient
    monkeypatch.setattr("app.services.push.httpx.AsyncClient", lambda **kwargs: original(
        transport=httpx.MockTransport(handle)))
    asyncio.run(run())
    assert hits == [near["endpoint"]]
