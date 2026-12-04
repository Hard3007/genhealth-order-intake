"""Field validators. Pure functions: no I/O, `today` injectable.

Each validator returns (normalized_value | None, issues).

Policy (CLAUDE.md):
- Missing, unreadable or malformed value -> None plus an "error" issue.
- Clearly written but suspicious value -> value kept plus a "warning" issue.

Issue messages never contain the value itself, so issues are safe to log.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any

ORDER_FIELDS: tuple[str, ...] = (
    "patient_first_name",
    "patient_last_name",
    "patient_dob",
    "provider_name",
    "provider_npi",
)

Issue = dict[str, str]
Result = tuple[Any, list[Issue]]

MAX_AGE_YEARS = 120
NAME_MAX_LEN = 100
NAME_PUNCTUATION = frozenset(" -'.")

# Trailing credentials stripped from provider names, compared with dots/hyphens removed.
CREDENTIALS = frozenset(
    {
        "MD", "DO", "DPM", "NP", "PA", "PAC", "RN", "APRN", "FNP", "FNPC", "FNPBC",
        "ANP", "CNP", "DNP", "PHD", "DC", "OD", "DDS", "DMD", "MBBS", "PT", "DPT",
        "OT", "OTR", "CRNP", "ARNP", "FACS", "FACP", "FAAOS",
    }
)
HONORIFICS = frozenset({"DR", "DOCTOR"})


def make_issue(field: str, level: str, code: str, message: str) -> Issue:
    return {"field": field, "level": level, "code": code, "message": message}


def _error(field: str, code: str, message: str) -> Result:
    return None, [make_issue(field, "error", code, message)]


def _is_blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and value.strip() == "")


# --- NPI ----------------------------------------------------------------------------


def npi_checksum_ok(npi: str) -> bool:
    """CMS NPI check digit: Luhn over '80840' + the first 9 digits."""
    digits = [int(c) for c in "80840" + npi[:9]]
    total = 0
    # Double every second digit starting from the rightmost of the payload.
    for i, d in enumerate(reversed(digits)):
        if i % 2 == 0:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    check = (10 - total % 10) % 10
    return check == int(npi[9])


def validate_npi(value: Any, field: str = "provider_npi") -> Result:
    if _is_blank(value):
        return _error(field, "missing", "NPI is missing")
    npi = re.sub(r"[\s\-]", "", str(value))
    if not (len(npi) == 10 and npi.isascii() and npi.isdigit()):
        return _error(field, "malformed", "NPI must be exactly 10 digits")
    if not npi_checksum_ok(npi):
        return npi, [
            make_issue(field, "warning", "checksum_failed", "NPI check digit is invalid; verify the number")
        ]
    return npi, []


# --- DOB ----------------------------------------------------------------------------

_MONTHS = {
    m: i
    for i, names in enumerate(
        [
            ("jan", "january"), ("feb", "february"), ("mar", "march"), ("apr", "april"),
            ("may",), ("jun", "june"), ("jul", "july"), ("aug", "august"),
            ("sep", "sept", "september"), ("oct", "october"), ("nov", "november"),
            ("dec", "december"),
        ],
        start=1,
    )
    for m in names
}

_NUMERIC_US = re.compile(r"^(\d{1,2})\s*[/\-.]\s*(\d{1,2})\s*[/\-.]\s*(\d{2}|\d{4})$")
_ISO = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})$")
_MONTH_FIRST = re.compile(r"^([A-Za-z]+)\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})$")
_DAY_FIRST = re.compile(r"^(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]+)\.?,?\s+(\d{4})$")


class ImpossibleDate(Exception):
    """Matched a date format but the calendar date does not exist (e.g. 2/30)."""


def _make_date(year: int, month: int, day: int) -> date:
    try:
        return date(year, month, day)
    except ValueError:
        raise ImpossibleDate from None


def _resolve_two_digit_year(yy: int, month: int, day: int, today: date) -> date:
    """A 2-digit birth year resolves to the most recent century that is not in the future."""
    for year in (2000 + yy, 1900 + yy):
        try:
            candidate = date(year, month, day)
        except ValueError:
            continue
        if candidate <= today:
            return candidate
    raise ImpossibleDate


def parse_us_date(text: str, today: date) -> date | None:
    """Parse common US date formats. Returns None if no format matches.

    Raises ImpossibleDate when the text matches a format but is not a real date.
    Numeric dates are read month-first (US convention).
    """
    s = " ".join(text.strip().split())
    if m := _ISO.match(s):
        return _make_date(int(m[1]), int(m[2]), int(m[3]))
    if m := _NUMERIC_US.match(s):
        month, day, year_s = int(m[1]), int(m[2]), m[3]
        if len(year_s) == 2:
            return _resolve_two_digit_year(int(year_s), month, day, today)
        return _make_date(int(year_s), month, day)
    if m := _MONTH_FIRST.match(s):
        month = _MONTHS.get(m[1].lower())
        if month is None:
            return None
        return _make_date(int(m[3]), month, int(m[2]))
    if m := _DAY_FIRST.match(s):
        month = _MONTHS.get(m[2].lower())
        if month is None:
            return None
        return _make_date(int(m[3]), month, int(m[1]))
    return None


def _age_on(dob: date, today: date) -> int:
    return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))


def validate_dob(value: Any, today: date | None = None, field: str = "patient_dob") -> Result:
    today = today or date.today()
    if _is_blank(value):
        return _error(field, "missing", "Date of birth is missing")
    if isinstance(value, datetime):
        dob: date | None = value.date()
    elif isinstance(value, date):
        dob = value
    else:
        try:
            dob = parse_us_date(str(value), today)
        except ImpossibleDate:
            return _error(field, "invalid_date", "Date of birth is not a real calendar date")
        if dob is None:
            return _error(field, "malformed", "Date of birth is not in a recognized date format")
    if dob > today:
        return _error(field, "dob_in_future", "Date of birth is in the future")
    if _age_on(dob, today) > MAX_AGE_YEARS:
        return dob, [
            make_issue(field, "warning", "age_over_120", "Patient would be over 120 years old; verify the date")
        ]
    return dob, []


# --- Names --------------------------------------------------------------------------


def _clean_name(value: str) -> str:
    s = value.replace("’", "'").replace("‘", "'").replace("ʼ", "'")
    return " ".join(s.split())


def _fix_all_caps(name: str) -> str:
    """'MARIE' -> 'Marie', "O'BRIEN" -> "O'Brien". Mixed case is left untouched."""
    letters = [c for c in name if c.isalpha()]
    if letters and all(c.isupper() for c in letters) and len(letters) > 1:
        return name.title()
    return name


def _check_name(field: str, name: str, label: str) -> Result:
    if not any(c.isalpha() for c in name):
        return _error(field, "malformed", f"{label} contains no letters")
    if any(not (c.isalpha() or c in NAME_PUNCTUATION) for c in name):
        return _error(field, "malformed", f"{label} contains characters that are not allowed")
    if len(name) > NAME_MAX_LEN:
        return _error(field, "malformed", f"{label} is too long")
    return _fix_all_caps(name), []


def validate_person_name(value: Any, field: str, label: str = "Name") -> Result:
    if _is_blank(value):
        return _error(field, "missing", f"{label} is missing")
    return _check_name(field, _clean_name(str(value)), label)


def _credential_key(token: str) -> str:
    return re.sub(r"[.\-]", "", token).upper()


def strip_credentials(name: str) -> str:
    """Remove a leading 'Dr.' and trailing credentials ('Arjun Raj D.P.M' -> 'Arjun Raj').

    A trailing token is only stripped while at least two name tokens remain, so a
    surname such as 'Do' in 'Anh Do' is never mistaken for a credential.
    """
    s = _clean_name(name)
    # "Jane Doe, MD, FACS" -> drop comma-separated credential groups at the end.
    parts = [p.strip() for p in s.split(",")]
    while len(parts) > 1 and all(_credential_key(t) in CREDENTIALS for t in parts[-1].split()):
        parts.pop()
    if len(parts) == 2 and all(parts):  # "Raj, Arjun DPM" -> "Arjun Raj"
        given = parts[1].split()
        while len(given) > 1 and _credential_key(given[-1]) in CREDENTIALS:
            given.pop()
        parts = [" ".join(given), parts[0]]
    elif len(parts) > 2:
        return s  # unexpected comma structure: leave it for the validator to reject
    tokens = " ".join(parts).split()
    if len(tokens) > 1 and _credential_key(tokens[0]) in HONORIFICS:
        tokens = tokens[1:]
    while len(tokens) > 2 and _credential_key(tokens[-1]) in CREDENTIALS:
        tokens.pop()
    return " ".join(tokens)


def validate_provider_name(value: Any, field: str = "provider_name") -> Result:
    if _is_blank(value):
        return _error(field, "missing", "Provider name is missing")
    return _check_name(field, strip_credentials(str(value)), "Provider name")


# --- Dispatch -----------------------------------------------------------------------


def validate_field(field: str, value: Any, *, today: date | None = None) -> Result:
    if field == "patient_first_name":
        return validate_person_name(value, field, "Patient first name")
    if field == "patient_last_name":
        return validate_person_name(value, field, "Patient last name")
    if field == "patient_dob":
        return validate_dob(value, today, field)
    if field == "provider_name":
        return validate_provider_name(value, field)
    if field == "provider_npi":
        return validate_npi(value, field)
    raise ValueError(f"unknown order field: {field}")


def compute_status(issues: list[Issue]) -> str:
    return "needs_review" if issues else "complete"
