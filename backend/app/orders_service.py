"""Applying field values to an Order: validate, store, recompute issues and status.

Two sources of values:
- "extraction": values read from a document. Validation policy applies as-is:
  malformed -> None + error issue, suspicious -> kept + warning issue.
- "human": values typed by a user (POST/PATCH /orders). A malformed value is rejected
  with FieldValidationError (HTTP 422) instead of being silently dropped. Missing
  values are allowed (the order is saved as needs_review), and warned values are kept.

A reviewer confirms a warned value by listing the field in `confirm`: its open
warnings move from `issues` to `confirmed_warnings`. Errors cannot be confirmed.
Changing a field's value later discards its earlier confirmations.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any, Literal

from app.extraction.validators import ORDER_FIELDS, compute_status, validate_field
from app.models import Order


class FieldValidationError(Exception):
    def __init__(self, issues: list[dict]) -> None:
        super().__init__("invalid order fields")
        self.issues = issues


def _field_rank(issue: dict) -> int:
    field = issue["field"]
    return ORDER_FIELDS.index(field) if field in ORDER_FIELDS else len(ORDER_FIELDS)


def apply_fields(
    order: Order,
    values: dict[str, Any],
    *,
    source: Literal["human", "extraction"],
    extra_issues: list[dict] | None = None,
    confirm: list[str] | tuple[str, ...] = (),
    today: date | None = None,
) -> None:
    """Set the given fields on the order and re-validate them.

    Issues for fields not in `values` are kept (so an extraction issue on an untouched
    field survives a PATCH). Issues for fields in `values` are replaced by the result
    of validating the new value. `extra_issues` (extraction-specific errors such as
    not_found_in_text) replace the generic "missing" error for the same field.
    The order is not modified if FieldValidationError is raised.
    """
    unknown = [f for f in confirm if f not in ORDER_FIELDS]
    if unknown:
        raise ValueError(f"unknown fields in confirm: {unknown}")

    changed = [f for f in ORDER_FIELDS if f in values]
    normalized: dict[str, Any] = {}
    new_issues: list[dict] = []
    rejected: list[dict] = []
    for field in changed:
        value, issues = validate_field(field, values[field], today=today)
        normalized[field] = value
        for issue in issues:
            if source == "human" and issue["level"] == "error" and issue["code"] != "missing":
                rejected.append(issue)
            else:
                new_issues.append(issue)
    if rejected:
        raise FieldValidationError(rejected)

    for extra in extra_issues or []:
        field = extra["field"]
        if field in changed and normalized[field] is None:
            new_issues = [i for i in new_issues if not (i["field"] == field and i["code"] == "missing")]
            new_issues.append(extra)

    for field, value in normalized.items():
        setattr(order, field, value)

    kept = [i for i in (order.issues or []) if i["field"] not in changed]
    issues = kept + new_issues
    confirmed = [c for c in (order.confirmed_warnings or []) if c["field"] not in changed]

    now = datetime.now(UTC).isoformat()
    for field in confirm:
        for issue in [i for i in issues if i["field"] == field and i["level"] == "warning"]:
            issues.remove(issue)
            confirmed.append({**issue, "confirmed_at": now})

    order.issues = sorted(issues, key=_field_rank)
    order.confirmed_warnings = sorted(confirmed, key=_field_rank)
    order.status = compute_status(order.issues)
