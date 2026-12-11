"""Auth request / response shapes."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=200)


class UserView(BaseModel):
    id: UUID
    email: str
    name: str
    is_demo: bool
    role: str  # admin | org_admin | recruiter | candidate
    email_verified: bool = True
    organization: str | None = None  # the institute's name
    # Only right after sign-up in dev (console email backend): the emailed code.
    dev_code: str | None = None


class VerifyRequest(BaseModel):
    code: str = Field(min_length=4, max_length=12)


class CodeSent(BaseModel):
    sent_to: str
    expires_at: datetime
    dev_code: str | None = None  # dev only (console email backend)


class DemoLoginView(BaseModel):
    """One of the four demo logins (app/services/demo_logins.py), outside prod only."""

    key: str
    label: str
    email: str
    password: str
    what: str
    ready: bool  # the account exists and its password works (make demo-plans makes it so)


class DemoInfo(BaseModel):
    """Shown on the sign-in page outside prod so a visitor can try the product."""

    email: str
    password: str
