"""Account approval is independent of email authentication and report moderation."""
import base64
import binascii
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=100)]
AccountStatus = Literal["unsubmitted", "pending", "approved", "rejected"]


class IdentityDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")
    media_type: Literal["application/pdf", "image/jpeg", "image/png"]
    data: str = Field(min_length=1, max_length=2_800_000)

    @model_validator(mode="after")
    def validate_document(self):
        try:
            content = base64.b64decode(self.data, validate=True)
        except (ValueError, binascii.Error):
            raise ValueError("Invalid identity document") from None
        signatures = {"application/pdf": b"%PDF-", "image/jpeg": b"\xff\xd8\xff", "image/png": b"\x89PNG\r\n\x1a\n"}
        if len(content) > 2 * 1024 * 1024 or not content.startswith(signatures[self.media_type]):
            raise ValueError("Upload a PDF, JPEG or PNG identity document, at most 2 MB")
        return self


class AccountDetails(BaseModel):
    model_config = ConfigDict(extra="forbid")
    full_name: ShortText
    city: ShortText
    phone: Annotated[str, StringConstraints(pattern=r"^\+923\d{9}$")]
    role: Literal["citizen", "volunteer"]
    cnic: Annotated[str, StringConstraints(pattern=r"^\d{13}$")] | None = None
    coverage_area: ShortText | None = None
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=20, max_length=1000)] | None = None


class AccountApplication(AccountDetails):
    document: IdentityDocument | None = None

    @model_validator(mode="after")
    def require_kyc(self):
        if self.role == "volunteer" and not all((self.cnic, self.coverage_area, self.reason, self.document)):
            raise ValueError("Volunteer applications require CNIC, coverage area, reason and an identity document")
        if self.role == "citizen" and any((self.cnic, self.coverage_area, self.reason, self.document)):
            raise ValueError("Identity documents are only accepted for volunteer KYC")
        return self


class AccountRecord(BaseModel):
    user_id: str
    email: str
    application: AccountDetails
    status: AccountStatus
    revision: int = 1
    submitted_at: str
    reviewed_at: str | None = None
    reviewed_by: str | None = None
    decision_reason: str | None = None
    can_review_accounts: bool = False


class AccountView(BaseModel):
    user_id: str
    email: str
    full_name: str = ""
    city: str = ""
    phone: str = ""
    role: Literal["citizen", "volunteer"] = "citizen"
    status: AccountStatus = "unsubmitted"
    revision: int = 0
    verification_status: Literal["unsubmitted", "pending", "verified", "rejected"] = "unsubmitted"
    decision_reason: str | None = None
    reviewed_at: str | None = None
    can_review_accounts: bool = False
    is_admin: bool = False


class AccountDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approved", "rejected"]
    revision: int = Field(ge=1)
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=10, max_length=1000)]
    grant_reviewer: bool = False

    @model_validator(mode="after")
    def rejected_has_no_permissions(self):
        if self.decision == "rejected" and self.grant_reviewer:
            raise ValueError("Rejected accounts cannot review applications")
        return self
