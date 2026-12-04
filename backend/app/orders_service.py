"""Applying field values to an Order: validate, store, recompute issues and status."""

from __future__ import annotations

from datetime import date
from typing import Any

from app.models import Order
from app.validation import ORDER_FIELDS, compute_status, validate_field


def _field_rank(issue: dict) -> int:
    field = issue["field"]
    return ORDER_FIELDS.index(field) if field in ORDER_FIELDS else len(ORDER_FIELDS)


def apply_fields(
    order: Order,
    values: dict[str, Any],
    *,
    extra_issues: list[dict] | None = None,
    today: date | None = None,
) -> None:
    """Set the given fields on the order and re-validate them.

    Issues for fields not in `values` are kept as they are (so an extraction issue on an
    untouched field survives a PATCH). Issues for fields in `values` are replaced by the
    result of validating the new value. `extra_issues` (e.g. from extraction) are added
    for fields that come out of validation without a value.
    """
    changed = [f for f in ORDER_FIELDS if f in values]
    kept = [i for i in (order.issues or []) if i["field"] not in changed]

    new_issues: list[dict] = []
    for field in changed:
        normalized, issues = validate_field(field, values[field], today=today)
        setattr(order, field, normalized)
        new_issues.extend(issues)

    for extra in extra_issues or []:
        if extra["field"] in changed and getattr(order, extra["field"]) is None:
            # Prefer the specific extraction reason (unreadable, conflicting_values)
            # over the generic "missing" for the same field.
            new_issues = [
                i
                for i in new_issues
                if not (i["field"] == extra["field"] and i["code"] == "missing")
            ]
            new_issues.append(extra)

    order.issues = sorted(kept + new_issues, key=_field_rank)
    order.status = compute_status(order.issues)
