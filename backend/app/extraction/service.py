"""Turn raw model output into order values plus extraction issues.

The model's values are untrusted. Each one is:
1. checked against the PDF's text layer when the value's page is born-digital
   (a value that is not in the text is treated as a hallucination: null + error), then
2. passed to the field validators by orders_service.apply_fields.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import Any

import pydantic

from app.extraction.client import ExtractionClient, ExtractionError
from app.extraction.pdf import PdfInfo, preflight
from app.extraction.schema import RawExtraction
from app.extraction.validators import ORDER_FIELDS, ImpossibleDate, make_issue, parse_us_date

_DATE_CANDIDATES = re.compile(
    r"\d{4}-\d{1,2}-\d{1,2}"
    r"|\d{1,2}\s*[/\-.]\s*\d{1,2}\s*[/\-.]\s*\d{2,4}"
    r"|[A-Za-z]+\.?\s+\d{1,2}(?:st|nd|rd|th)?,?\s+\d{4}"
    r"|\d{1,2}(?:st|nd|rd|th)?\s+[A-Za-z]+\.?,?\s+\d{4}"
)


def parse_raw(data: Any) -> RawExtraction:
    try:
        return RawExtraction.model_validate(data)
    except pydantic.ValidationError:
        raise ExtractionError("model output did not match the schema") from None


def _norm_text(s: str) -> str:
    s = s.replace("’", "'").replace("‘", "'")
    return " ".join(s.split()).casefold()


def _found_name(value: str, text: str) -> bool:
    haystack = _norm_text(text)
    tokens = [t.strip(".,") for t in _norm_text(value).split()]
    tokens = [t for t in tokens if t]
    return bool(tokens) and all(t in haystack for t in tokens)


def _found_npi(value: str, text: str) -> bool:
    digits = re.sub(r"\D", "", value)
    return bool(digits) and digits in re.sub(r"[\s\-]", "", text)


def _found_date(value: str, text: str, today: date) -> bool:
    if _norm_text(value) in _norm_text(text):
        return True
    try:
        target = parse_us_date(value, today)
    except ImpossibleDate:
        return False
    if target is None:
        return False
    for match in _DATE_CANDIDATES.finditer(text):
        try:
            if parse_us_date(match.group(0), today) == target:
                return True
        except ImpossibleDate:
            continue
    return False


def found_in_text(field: str, value: str, text: str, today: date) -> bool:
    if field == "provider_npi":
        return _found_npi(value, text)
    if field == "patient_dob":
        return _found_date(value, text, today)
    return _found_name(value, text)


def _checkable_text(page: int | None, pdf: PdfInfo) -> str | None:
    """Text to verify a value against, or None if the value cannot be checked.

    The value's page must be born-digital. The whole document's digital text is then
    searched, so an off-by-one page number from the model does not cause a false error.
    If the page is unknown, the check runs only when every page is digital.
    """
    digital_text = "\n".join(p.text for p in pdf.pages if p.is_digital)
    if page is not None and 1 <= page <= pdf.page_count:
        return digital_text if pdf.pages[page - 1].is_digital else None
    if pdf.pages and all(p.is_digital for p in pdf.pages):
        return digital_text
    return None


def build_values(
    raw: RawExtraction, pdf: PdfInfo, *, today: date | None = None
) -> tuple[dict[str, str | None], list[dict]]:
    """Return (values to validate, extraction issues) from the model output."""
    today = today or date.today()
    values: dict[str, str | None] = {}
    issues: list[dict] = []
    for field in ORDER_FIELDS:
        extracted = getattr(raw, field)
        value = extracted.value.strip() if extracted.value and extracted.value.strip() else None
        if value is not None:
            text = _checkable_text(extracted.page, pdf)
            if text is not None and not found_in_text(field, value, text, today):
                issues.append(
                    make_issue(
                        field,
                        "error",
                        "not_found_in_text",
                        "Extracted value does not appear in the document text; enter it manually",
                    )
                )
                value = None
        values[field] = value
    return values, issues


@dataclass(frozen=True)
class ExtractionOutcome:
    pdf: PdfInfo
    raw: RawExtraction
    values: dict[str, str | None]
    issues: list[dict]


def extract_document(
    data: bytes, client: ExtractionClient, *, max_pages: int, today: date | None = None
) -> ExtractionOutcome:
    """Preflight the PDF, call the model, and check its values against the text layer.

    Raises PdfRejected or ExtractionError. The caller validates `values` (with `issues`
    as extra issues) through orders_service.apply_fields.
    """
    pdf = preflight(data, max_pages=max_pages)
    raw = parse_raw(client.extract(data))
    values, issues = build_values(raw, pdf, today=today)
    return ExtractionOutcome(pdf=pdf, raw=raw, values=values, issues=issues)
