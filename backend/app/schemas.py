from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Issue(BaseModel):
    field: str
    level: Literal["error", "warning"]
    code: str
    message: str


class OrderFields(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    patient_first_name: str | None = Field(default=None, max_length=100)
    patient_last_name: str | None = Field(default=None, max_length=100)
    patient_dob: date | None = None
    provider_name: str | None = Field(default=None, max_length=200)
    provider_npi: str | None = Field(default=None, max_length=20)


class OrderCreate(OrderFields):
    pass


class OrderUpdate(OrderFields):
    """Partial update: only fields present in the request body are changed."""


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
    source_filename: str | None
    page_count: int | None
    created_at: datetime
    updated_at: datetime
