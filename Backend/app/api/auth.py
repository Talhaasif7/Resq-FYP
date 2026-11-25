"""Account endpoints use request-scoped, token-bound provider calls."""
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, EmailStr, Field, StringConstraints

from app.core.config import settings
from app.db.accounts import AccountRepository, get_account_repository
from app.models.auth import AccessSession
from app.services.auth_provider import auth_request, bearer, get_current_user, CurrentUser

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginInput(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class SignupInput(LoginInput):
    password: str = Field(min_length=8, max_length=128)
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=100)]
    city: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=100)]
    role: Literal["citizen", "volunteer"] = "citizen"
    phone: Annotated[str, StringConstraints(pattern=r"^\+923\d{9}$")]


class EmailInput(BaseModel):
    email: EmailStr


class ResetInput(BaseModel):
    new_password: str = Field(min_length=8, max_length=128)


class EmailCodeInput(EmailInput):
    code: Annotated[str, StringConstraints(pattern=r"^\d{6,10}$")]


@router.post("/signup", status_code=201)
def signup(data: SignupInput):
    user = auth_request("POST", "signup", redirect_to=f"{settings.FRONTEND_URL.rstrip('/')}/signin", body={"email": str(data.email), "password": data.password,
                  "data": {"full_name": data.name, "city": data.city, "role": data.role, "phone": data.phone}})
    if user.get("identities") == []:
        raise HTTPException(409, "An account with this email already exists. Please sign in.")
    return {"message": "Verify your email, then submit your ResQ account for approval.", "requires_verification": True}


@router.post("/signin")
@router.post("/login")
def login(data: LoginInput, response: Response, repository: AccountRepository = Depends(get_account_repository)):
    if not repository.track_login(str(data.email), "check"):
        raise HTTPException(429, "Too many failed sign-in attempts. Try again in 15 minutes.")
    try:
        session = auth_request("POST", "token?grant_type=password", body=data.model_dump())
    except HTTPException as exc:
        if exc.status_code == 401:
            repository.track_login(str(data.email), "failure")
        raise
    repository.track_login(str(data.email), "success")
    session = AccessSession.model_validate(session).model_dump()
    response.headers["Cache-Control"] = "no-store"
    return {"message": "Login successful", "session": session}


@router.post("/verify-email")
def verify_email(data: EmailCodeInput, response: Response):
    payload = auth_request("POST", "verify", body={"email": str(data.email), "token": data.code, "type": "email"})
    response.headers["Cache-Control"] = "no-store"
    return {"session": AccessSession.model_validate(payload).model_dump()}


@router.get("/me", response_model=CurrentUser)
def me(user: CurrentUser = Depends(get_current_user)):
    return user


@router.post("/forgot-password")
def forgot_password(data: EmailInput):
    try:
        auth_request("POST", "recover", body={"email": str(data.email)},
                     redirect_to=f"{settings.FRONTEND_URL.rstrip('/')}/reset-password")
    except HTTPException as exc:
        if exc.status_code in (429, 503):
            raise
    return {"message": "If an account exists, password reset instructions have been sent."}


@router.post("/reset-password")
def reset_password(data: ResetInput, user: CurrentUser = Depends(get_current_user),
                   credentials: HTTPAuthorizationCredentials = Depends(bearer)):
    auth_request("PUT", "user", token=credentials.credentials, body={"password": data.new_password})
    return {"message": "Password has been reset successfully."}


@router.post("/resend-verification")
def resend_verification(data: EmailInput):
    auth_request("POST", "resend", body={"type": "signup", "email": str(data.email)})
    return {"message": "If verification is required, an email has been sent."}


@router.post("/logout")
def logout(user: CurrentUser = Depends(get_current_user),
           credentials: HTTPAuthorizationCredentials = Depends(bearer)):
    auth_request("POST", "logout", token=credentials.credentials)
    return {"message": "Logged out successfully"}
