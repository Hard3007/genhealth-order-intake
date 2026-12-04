"""Field validation for orders.

Policy (see CLAUDE.md):
- Missing, unreadable or malformed value: value becomes None plus an "error" issue.
- Clearly written but suspicious value: value kept plus a "warning" issue.
- Any issue makes the order "needs_review"; otherwise it is "complete".
"""

from __future__ import annotations

from datetime import date
from typing import Any

ORDER_FIELDS: tuple[str, ...] = (
    "patient_first_name",
    "patient_last_name",
    "patient_dob",
    "provider_name",
    "provider_npi",
)


def make_issue(field: str, level: str, code: str, message: str) -> dict[str, str]:
    return {"field": field, "level": level, "code": code, "message": message}


def _is_blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and value.strip() == "")


def validate_field(field: str, value: Any, *, today: date | None = None) -> tuple[Any, list[dict]]:
    """Validate one field. Returns (normalized value, issues)."""
    if _is_blank(value):
        return None, [make_issue(field, "error", "missing", f"{field} is missing")]
    return value, []


def compute_status(issues: list[dict]) -> str:
    return "needs_review" if issues else "complete"
