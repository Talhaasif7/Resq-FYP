from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from fastapi import HTTPException

from app.services import auth_provider


def test_pooled_requests_do_not_share_user_credentials(monkeypatch):
    monkeypatch.setattr(auth_provider.settings, "SUPABASE_URL", "https://accounts.example.test")
    monkeypatch.setattr(auth_provider.settings, "SUPABASE_ANON_KEY", "public-test-key")

    def respond(request):
        return httpx.Response(200, json={"id": request.headers["authorization"]})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        monkeypatch.setattr(auth_provider, "get_http_client", lambda: client)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda token: auth_provider.auth_request("GET", "user", token=token),
                                    ["citizen-token", "volunteer-token"]))
        assert results == [{"id": "Bearer citizen-token"}, {"id": "Bearer volunteer-token"}]
        assert "authorization" not in client.headers


def test_provider_error_bodies_are_never_forwarded_to_users(monkeypatch):
    monkeypatch.setattr(auth_provider.settings, "SUPABASE_URL", "https://accounts.example.test")
    monkeypatch.setattr(auth_provider.settings, "SUPABASE_ANON_KEY", "public-test-key")
    with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(401, json=["private-provider-details"]))) as client:
        monkeypatch.setattr(auth_provider, "get_http_client", lambda: client)
        with pytest.raises(HTTPException) as result:
            auth_provider.auth_request("GET", "user", token="expired")
        assert result.value.status_code == 401
        assert "private" not in result.value.detail
