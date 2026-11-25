import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db.reports import SQLiteReportRepository, get_report_repository
from app.db.accounts import SQLiteAccountRepository, get_account_repository
from app.models.accounts import AccountApplication, AccountDecision
from app.main import create_app
from app.services.auth_provider import CurrentUser, get_current_user
from app.services.official_feeds import get_feed_sources
from app.db.notifications import get_notification_repository,SQLiteNotificationRepository
from app.db.shelters import SQLiteShelterRepository, get_shelter_repository
from app.db.sos import SQLiteSOSRepository, get_sos_repository
from app.db.app_settings import SQLiteSettingsRepository, get_settings_repository


@pytest.fixture(autouse=True)
def no_voice_models(monkeypatch):
    """Tests never download or load the real voice models; test_voice uses a stand-in."""
    from app.core.config import settings
    monkeypatch.setattr(settings, "ENABLE_VOICE_MODELS", False)


@pytest.fixture
def repository(tmp_path):
    return SQLiteReportRepository(str(tmp_path / "reports.sqlite3"))


@pytest.fixture
def accounts(repository):
    return SQLiteAccountRepository(repository.path)


def approve_account(accounts, user_id):
    accounts.submit(user_id, "person@example.com", AccountApplication(full_name="Test Citizen", city="Lahore", phone="+923001234567", role="citizen"))
    accounts.decide(user_id, "admin-1", AccountDecision(decision="approved", revision=1, reason="Identity independently checked"), admin=True)


@pytest.fixture
def app(repository, accounts):
    application = create_app()
    application.dependency_overrides[get_report_repository] = lambda: repository
    application.dependency_overrides[get_account_repository] = lambda: accounts
    # Regression cases isolate their storage; simulator startup is covered in
    # the ingestion suite with this source dependency restored.
    application.dependency_overrides[get_feed_sources] = lambda: []
    application.dependency_overrides[get_notification_repository] = lambda: SQLiteNotificationRepository(repository.path)
    shelters = SQLiteShelterRepository(repository.path)
    application.dependency_overrides[get_shelter_repository] = lambda: shelters
    sos = SQLiteSOSRepository(repository.path)
    application.dependency_overrides[get_sos_repository] = lambda: sos
    platform = SQLiteSettingsRepository(repository.path)
    application.dependency_overrides[get_settings_repository] = lambda: platform
    return application


@pytest.fixture
def client(app):
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.fixture
def citizen(app, accounts):
    approve_account(accounts, "citizen-1")
    user = CurrentUser(id="citizen-1", user_metadata={"role": "volunteer", "verification_status": "verified"})
    app.dependency_overrides[get_current_user] = lambda: user
    return user


@pytest.fixture
def volunteer(app, accounts):
    approve_account(accounts, "volunteer-1")
    user = CurrentUser(id="volunteer-1", app_metadata={"role": "volunteer", "verification_status": "verified"})
    app.dependency_overrides[get_current_user] = lambda: user
    return user


@pytest.fixture
def report_data():
    return {"title": "Rising flood water near the bridge", "description": "I observed water covering the bridge approach near Mingora at 10am. The road is blocked.",
            "category": "floods", "severity": "moderate", "location": "Mingora, Swat, KPK",
            "latitude": 34.77, "longitude": 72.36}
