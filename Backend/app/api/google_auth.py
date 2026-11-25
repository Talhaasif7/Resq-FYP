"""Google OAuth through Supabase Auth, using an S256 PKCE code exchange."""
from time import time
from typing import Annotated
from urllib.parse import urlencode, urlsplit

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from app.core.config import settings
from app.services.auth_provider import auth_request
from app.models.auth import AccessSession

router = APIRouter(prefix="/auth/google", tags=["auth"])
Challenge = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{43}$")]


class StartInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    redirect_uri: str = Field(max_length=2048)
    code_challenge: Challenge
    state: Challenge


class ExchangeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    auth_code: str = Field(min_length=1, max_length=2048)
    code_verifier: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9._~-]{43,128}$")]


class ExchangeResponse(BaseModel):
    session: AccessSession


@router.post("/start")
def start_google(data: StartInput, response: Response):
    allowed = {f"{origin.rstrip('/')}/auth/callback"
               for origin in [settings.FRONTEND_URL, *settings.CORS_ORIGINS] if origin != "*"}
    if data.redirect_uri not in allowed:
        raise HTTPException(400, "This sign-in callback is not allowed.")
    provider = urlsplit(settings.SUPABASE_URL)
    if not provider.hostname or provider.username or provider.password or provider.query or provider.fragment:
        raise HTTPException(503, "Google sign-in is not configured. Please use email sign-in.")
    if provider.scheme != "https" and not (
        settings.ENVIRONMENT != "production" and provider.scheme == "http"
        and provider.hostname in {"localhost", "127.0.0.1"}
    ):
        raise HTTPException(503, "Google sign-in requires a secure account provider.")
    provider_settings = auth_request("GET", "settings")
    external = provider_settings.get("external")
    if not isinstance(external, dict) or external.get("google") is not True:
        raise HTTPException(503, "Google sign-in is not enabled. Please use email sign-in.")
    callback = f"{data.redirect_uri}?{urlencode({'state': data.state})}"
    query = urlencode({
        "provider": "google", "redirect_to": callback,
        "code_challenge": data.code_challenge, "code_challenge_method": "s256",
        "scopes": "openid email profile", "prompt": "select_account",
    })
    response.headers["Cache-Control"] = "no-store"
    return {"url": f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/authorize?{query}"}


@router.post("/exchange", response_model=ExchangeResponse)
def exchange_google(data: ExchangeInput, response: Response):
    payload = auth_request("POST", "token?grant_type=pkce", body=data.model_dump())
    try:
        session = AccessSession.model_validate(payload)
    except ValidationError:
        raise HTTPException(503, "Account service returned an invalid sign-in response.") from None
    now = int(time())
    session.expires_at = session.expires_at or now + session.expires_in
    if session.expires_at <= now:
        raise HTTPException(401, "This sign-in has expired. Please try Google sign-in again.")
    response.headers["Cache-Control"] = "no-store"
    return ExchangeResponse(session=session)
