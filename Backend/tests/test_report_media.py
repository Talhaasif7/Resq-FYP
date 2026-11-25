from uuid import uuid4

from app.db.media import SQLiteMediaRepository, get_media_repository
from app.models.reports import Crisis
from app.services.auth_provider import CurrentUser, get_current_user
from conftest import approve_account


def saved_report(repository, owner="citizen-1"):
    report = Crisis(
        id=str(uuid4()), title="Flood beside the bridge", titleUr="Flood beside the bridge",
        description="Water is rising across the bridge approach.", location="Lahore",
        locationUr="Lahore", category="floods", severity="high", trustScore=50,
        latitude=31.52, longitude=74.35,
    )
    repository.save_report(report, owner)
    return report


def test_audio_evidence_is_private_and_language_tagged(client, app, repository, accounts, citizen):
    media = SQLiteMediaRepository(repository.path)
    app.dependency_overrides[get_media_repository] = lambda: media
    report = saved_report(repository)
    url = f"/verify/report/{report.id}/media"
    body = b"\x1a\x45\xdf\xa3" + b"voice-data"
    response = client.post(url, files={"file": ("urdu.webm", body, "audio/webm")},
                           data={"language": "ur"})
    assert response.status_code == 201
    assert response.json()["language"] == "ur"
    assert response.json()["kind"] == "audio"
    media_id = response.json()["id"]
    assert client.get(url).json()[0]["id"] == media_id
    download = client.get(f"{url}/{media_id}")
    assert download.status_code == 200
    assert download.content == body
    assert download.headers["cache-control"] == "private, no-store"
    assert "attachment" in download.headers["content-disposition"]

    approve_account(accounts, "other-1")
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(id="other-1")
    assert client.get(url).status_code == 403
    assert client.get(f"{url}/{media_id}").status_code == 403
    assert client.post(url, files={"file": ("other.webm", body, "audio/webm")},
                       data={"language": "en"}).status_code == 403


def test_verified_reviewer_can_access_evidence_but_cannot_upload(client, app, repository, citizen, volunteer):
    media = SQLiteMediaRepository(repository.path)
    app.dependency_overrides[get_media_repository] = lambda: media
    report = saved_report(repository)
    app.dependency_overrides[get_current_user] = lambda: citizen
    url = f"/verify/report/{report.id}/media"
    uploaded = client.post(url, files={"file": ("site.png", b"\x89PNG\r\n\x1a\nimage", "image/png")})
    assert uploaded.status_code == 201
    app.dependency_overrides[get_current_user] = lambda: volunteer
    assert client.get(url).status_code == 200
    assert client.get(f"{url}/{uploaded.json()['id']}").status_code == 200
    assert client.post(url, files={"file": ("site.png", b"\x89PNG\r\n\x1a\nimage", "image/png")}).status_code == 403


def test_media_validation_and_attachment_limit(client, app, repository, citizen):
    media = SQLiteMediaRepository(repository.path)
    app.dependency_overrides[get_media_repository] = lambda: media
    report = saved_report(repository)
    url = f"/verify/report/{report.id}/media"
    assert client.post(url, files={"file": ("fake.png", b"not a PNG", "image/png")}).status_code == 415
    assert client.post(url, files={"file": ("voice.webm", b"\x1a\x45\xdf\xa3" + b"x", "audio/webm")}).status_code == 400
    for _ in range(4):
        result = client.post(url, files={"file": ("site.png", b"\x89PNG\r\n\x1a\nimage", "image/png")})
        assert result.status_code == 201
    assert client.post(url, files={"file": ("site.png", b"\x89PNG\r\n\x1a\nimage", "image/png")}).status_code == 409
