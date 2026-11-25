from time import time
from urllib.parse import parse_qs, urlsplit

import pytest

from app.api import google_auth


@pytest.fixture
def google_provider(monkeypatch):
    monkeypatch.setattr(google_auth.settings, "SUPABASE_URL", "https://accounts.example.test")
    monkeypatch.setattr(google_auth.settings, "FRONTEND_URL", "http://localhost:8080")
    monkeypatch.setattr(google_auth.settings, "CORS_ORIGINS", ["http://localhost:8080", "http://127.0.0.1:8080"])
    monkeypatch.setattr(google_auth, "auth_request", lambda *args, **kwargs: {"external": {"google": True}})


def start_data(redirect="http://localhost:8080/auth/callback"):
    return {"redirect_uri": redirect, "code_challenge": "a" * 43, "state": "b" * 43}


@pytest.mark.parametrize("origin", ["http://localhost:8080", "http://127.0.0.1:8080"])
def test_google_start_binds_pkce_and_state_to_an_allowed_callback(client, google_provider, origin):
    response = client.post("/auth/google/start", json=start_data(f"{origin}/auth/callback"))
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    url = urlsplit(response.json()["url"])
    query = parse_qs(url.query)
    assert url.netloc == "accounts.example.test"
    assert url.path == "/auth/v1/authorize"
    assert query["provider"] == ["google"]
    assert query["code_challenge_method"] == ["s256"]
    assert query["code_challenge"] == ["a" * 43]
    assert query["scopes"] == ["openid email profile"]
    callback = urlsplit(query["redirect_to"][0])
    assert f"{callback.scheme}://{callback.netloc}{callback.path}" == f"{origin}/auth/callback"
    assert parse_qs(callback.query) == {"state": ["b" * 43]}


@pytest.mark.parametrize("redirect", [
    "https://evil.example/auth/callback", "http://localhost:8080/auth/callback?next=evil",
    "http://localhost:8080.evil.example/auth/callback", "//evil.example/auth/callback",
])
def test_google_start_rejects_unlisted_redirects(client, google_provider, monkeypatch, redirect):
    monkeypatch.setattr(google_auth, "auth_request", lambda *args, **kwargs: pytest.fail("Invalid callbacks cannot reach the provider"))
    assert client.post("/auth/google/start", json=start_data(redirect)).status_code == 400


def test_google_disabled_provider_has_a_clear_error(client, google_provider, monkeypatch):
    monkeypatch.setattr(google_auth, "auth_request", lambda *args, **kwargs: {"external": {"google": False}})
    response = client.post("/auth/google/start", json=start_data())
    assert response.status_code == 503
    assert "not enabled" in response.json()["detail"]


@pytest.mark.parametrize("changes", [{"code_challenge": "short"}, {"state": "short"}, {"role": "volunteer"}])
def test_google_start_validates_transaction_inputs(client, google_provider, changes):
    assert client.post("/auth/google/start", json={**start_data(), **changes}).status_code == 422


def provider_session():
    return {"access_token": "resq-access", "expires_in": 3600,
            "refresh_token": "private-refresh", "provider_token": "private-google-token",
            "provider_refresh_token": "private-google-refresh",
            "user": {"id": "google-user", "email": "person@gmail.com", "created_at": "2026-01-01T00:00:00Z",
                     "user_metadata": {"full_name": "Google User"}, "app_metadata": {"provider": "google"}}}


def test_google_exchange_forwards_pkce_and_excludes_provider_secrets(client, monkeypatch):
    def exchange(method, path, **kwargs):
        assert method == "POST" and path == "token?grant_type=pkce"
        assert kwargs == {"body": {"auth_code": "one-time-code", "code_verifier": "x" * 64}}
        return provider_session()
    monkeypatch.setattr(google_auth, "auth_request", exchange)
    response = client.post("/auth/google/exchange", json={"auth_code": "one-time-code", "code_verifier": "x" * 64})
    assert response.status_code == 200
    session = response.json()["session"]
    assert session["expires_at"] > int(time())
    assert session["user"]["app_metadata"] == {"provider": "google"}
    assert session["access_token"] == "resq-access"
    assert "private-" not in response.text
    assert "refresh_token" not in response.text
    assert response.headers["cache-control"] == "no-store"


def test_google_exchange_rejects_expired_and_invalid_provider_sessions(client, monkeypatch):
    monkeypatch.setattr(google_auth, "auth_request", lambda *args, **kwargs: {**provider_session(), "expires_at": 1})
    body = {"auth_code": "one-time-code", "code_verifier": "x" * 64}
    assert client.post("/auth/google/exchange", json=body).status_code == 401
    monkeypatch.setattr(google_auth, "auth_request", lambda *args, **kwargs: {"provider_token": "private-invalid"})
    response = client.post("/auth/google/exchange", json=body)
    assert response.status_code == 503
    assert "private-invalid" not in response.text


def test_google_exchange_rejects_missing_pkce_proof(client):
    assert client.post("/auth/google/exchange", json={"auth_code": "code", "code_verifier": "short"}).status_code == 422
