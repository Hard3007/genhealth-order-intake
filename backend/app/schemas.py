from __future__ import annotations

import re
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class UserCreate(BaseModel):
    email: str = Field(max_length=254)
    password: str

    @field_validator("email")
    @classmethod
    def _normalize_email(cls, v: str) -> str:
        v = v.strip().lower()
        if not _EMAIL_RE.match(v):
            raise ValueError("invalid email address")
        return v

    @field_validator("password")
    @classmethod
    def _password_length(cls, v: str) -> str:
        if len(v) < 8:
            raise ValueError("password must be at least 8 characters")
        if len(v.encode("utf-8")) > 72:  # bcrypt only uses the first 72 bytes
            raise ValueError("password must be at most 72 bytes")
        return v


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    created_at: datetime


class Token(BaseModel):
    access_token: str
    token_type: Literal["bearer"]


class Issue(BaseModel):
    field: str
    level: Literal["error", "warning"]
    code: str
    message: str


OrderField = Literal[
    "patient_first_name", "patient_last_name", "patient_dob", "provider_name", "provider_npi"
]


class ConfirmedWarning(Issue):
    confirmed_at: datetime


class OrderFields(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    patient_first_name: str | None = Field(default=None, max_length=100)
    patient_last_name: str | None = Field(default=None, max_length=100)
    # Accepts ISO (1980-12-10) or common US formats (12/10/1980); validated server-side.
    patient_dob: str | None = Field(default=None, max_length=40)
    provider_name: str | None = Field(default=None, max_length=200)
    provider_npi: str | None = Field(default=None, max_length=20)


class OrderCreate(OrderFields):
    pass


class OrderUpdate(OrderFields):
    """Partial update: only fields present in the request body are changed.

    `confirm_warnings` lists fields whose open warnings the reviewer accepts.
    """

    confirm_warnings: list[OrderField] = Field(default_factory=list)


class OrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    status: Literal["complete", "needs_review"]
    patient_first_name: str | None
    patient_last_name: str | None
    patient_dob: date | None
    provider_name: str | None
    provider_npi: str | None
    issues: list[Issue]
    confirmed_warnings: list[ConfirmedWarning]
    extraction_notes: str | None
    source_filename: str | None
    page_count: int | None
    created_at: datetime
    updated_at: datetime
