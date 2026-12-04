"""The structured output the model must return (also used to validate fake/garbage output)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class ExtractedField(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: str | None = Field(description="The value exactly as written, or null if absent or illegible.")
    evidence: str | None = Field(description="Verbatim text from the document that contains the value, or null.")
    page: int | None = Field(description="1-based page number where the evidence appears, or null.")


class RawExtraction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    patient_first_name: ExtractedField
    patient_last_name: ExtractedField
    patient_dob: ExtractedField
    provider_name: ExtractedField
    provider_npi: ExtractedField
    notes: str | None = Field(
        description="Anything a reviewer should know: conflicting values, illegible fields, ambiguity."
    )
