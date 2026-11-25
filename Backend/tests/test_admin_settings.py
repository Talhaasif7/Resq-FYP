import pytest

from app.services.auth_provider import CurrentUser, get_current_user


@pytest.fixture
def admin(app):
    user = CurrentUser(id="admin-fixture", app_metadata={"role": "admin"})
    app.dependency_overrides[get_current_user] = lambda: user
    return user


def test_default_threshold_is_forty(client, admin):
    view = client.get("/api/v1/admin/settings").json()
    assert view["suspicious_threshold"] == 40 and view["updated_by"] is None


def test_admin_changes_threshold_and_new_reports_use_it(client, app, admin, accounts, report_data):
    saved = client.post("/api/v1/admin/settings", json={"suspicious_threshold": 90})
    assert saved.status_code == 200
    assert saved.json()["suspicious_threshold"] == 90 and saved.json()["updated_by"] == "admin-fixture"

    from conftest import approve_account
    approve_account(accounts, "citizen-t")
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(id="citizen-t")
    report = client.post("/verify/report", json=report_data).json()
    assert report["new_report"]["trustScore"] < 90
    assert report["new_report"]["status"] == "suspicious" and report["verification"]["tier"] == "Flagged"


@pytest.mark.parametrize("value", [5, 95, "high"])
def test_threshold_bounds(client, admin, value):
    assert client.post("/api/v1/admin/settings", json={"suspicious_threshold": value}).status_code == 422


def test_unknown_settings_rejected(client, admin):
    assert client.post("/api/v1/admin/settings", json={"suspicious_threshold": 40, "debug": True}).status_code == 422


def test_non_admins_cannot_read_or_change_settings(client, volunteer):
    assert client.get("/api/v1/admin/settings").status_code == 403
    assert client.post("/api/v1/admin/settings", json={"suspicious_threshold": 10}).status_code == 403
