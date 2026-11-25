"""Stateless Supabase Auth adapter; never share mutable user sessions."""
from typing import Any

import httpx
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from app.core.config import settings
from app.core.transport import get_http_client

bearer = HTTPBearer(auto_error=False)


class CurrentUser(BaseModel):
    id: str
    email: str | None = None
    email_confirmed_at: str | None = None
    app_metadata: dict[str, Any] = Field(default_factory=dict)
    user_metadata: dict[str, Any] = Field(default_factory=dict)


def auth_request(method: str, path: str, *, body: dict | None = None,
                 token: str | None = None, admin: bool = False, redirect_to: str | None = None) -> dict:
    key = settings.SUPABASE_SERVICE_ROLE_KEY if admin else settings.SUPABASE_ANON_KEY
    if not settings.SUPABASE_URL or not key:
        raise HTTPException(503, "Account service is not configured. Please try again later.")
    headers = {"apikey": key, "Authorization": f"Bearer {token or key}"}
    try:
        response = get_http_client().request(method, f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/{path}",
                                            headers=headers, json=body, params={"redirect_to": redirect_to} if redirect_to else None)
    except httpx.RequestError:
        raise HTTPException(503, "Account service is temporarily unavailable.") from None
    if response.is_error:
        if response.status_code == 429:
            raise HTTPException(429, "Too many requests. Please wait before trying again.")
        try:
            payload = response.json()
            error_code = payload.get("error_code") if isinstance(payload, dict) else None
        except ValueError:
            error_code = None
        if path == "token?grant_type=password" and error_code == "email_not_confirmed":
            raise HTTPException(403, "Please verify your email before signing in.")
        if path == "signup" and error_code in {"user_already_exists", "email_exists"}:
            raise HTTPException(409, "An account with this email already exists. Please sign in.")
        if response.status_code >= 500:
            raise HTTPException(503, "Account service is temporarily unavailable.")
        if path == "token?grant_type=password":
            raise HTTPException(401, "Incorrect email or password.")
        raise HTTPException(401 if token or path.startswith("token") else 400,
                            "Unable to complete this account request. Check your details and try again.")
    payload = response.json() if response.content else {}
    if not isinstance(payload, dict):
        raise HTTPException(503, "Account service returned an invalid response.")
    return payload


def get_current_user(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> CurrentUser:
    if credentials is None:
        raise HTTPException(401, "Please sign in to continue.", headers={"WWW-Authenticate": "Bearer"})
    return CurrentUser.model_validate(auth_request("GET", "user", token=credentials.credentials))


