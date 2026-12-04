from __future__ import annotations

from datetime import date

import pytest

from app.extraction.validators import (
    npi_checksum_ok,
    strip_credentials,
    validate_dob,
    validate_field,
    validate_npi,
    validate_person_name,
    validate_provider_name,
)

TODAY = date(2026, 12, 4)


def codes(issues):
    return [(i["level"], i["code"]) for i in issues]


# --- NPI ----------------------------------------------------------------------------


@pytest.mark.parametrize("npi", ["1234567893", "1245319599", "1679576722"])
def test_valid_npis(npi):
    assert npi_checksum_ok(npi)
    assert validate_npi(npi) == (npi, [])


def test_sample_npi_fails_checksum_but_is_kept():
    value, issues = validate_npi("9182734556")
    assert value == "9182734556"
    assert codes(issues) == [("warning", "checksum_failed")]


@pytest.mark.parametrize("raw", ["123-456-7893", "123 456 7893", " 1234567893 "])
def test_npi_separators_stripped(raw):
    assert validate_npi(raw) == ("1234567893", [])


@pytest.mark.parametrize("raw", ["123456789", "12345678901", "12345A7893", "NPI 1234567893", "１２３４５６７８９３"])
def test_npi_malformed_is_error_and_null(raw):
    value, issues = validate_npi(raw)
    assert value is None
    assert codes(issues) == [("error", "malformed")]


@pytest.mark.parametrize("raw", [None, "", "   "])
def test_npi_missing(raw):
    assert validate_npi(raw) == (None, [{"field": "provider_npi", "level": "error", "code": "missing", "message": "NPI is missing"}])


def test_issue_messages_do_not_contain_the_value():
    _, issues = validate_npi("9182734556")
    assert "9182734556" not in issues[0]["message"]


# --- DOB ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("12/05/1950", date(1950, 12, 5)),  # US month-first
        ("1/2/1950", date(1950, 1, 2)),
        ("01-02-1950", date(1950, 1, 2)),
        ("01.02.1950", date(1950, 1, 2)),
        ("1950-01-02", date(1950, 1, 2)),
        ("December 5, 1950", date(1950, 12, 5)),
        ("Dec. 5, 1950", date(1950, 12, 5)),
        ("dec 5th 1950", date(1950, 12, 5)),
        ("5 December 1950", date(1950, 12, 5)),
        (" 12 / 05 / 1950 ", date(1950, 12, 5)),
        (date(1950, 12, 5), date(1950, 12, 5)),
    ],
)
def test_dob_formats(raw, expected):
    assert validate_dob(raw, TODAY) == (expected, [])


def test_two_digit_year_resolves_to_past():
    assert validate_dob("03/04/85", TODAY)[0] == date(1985, 3, 4)
    assert validate_dob("03/04/20", TODAY)[0] == date(2020, 3, 4)
    # 12/31/26 would be later this year -> previous century.
    assert validate_dob("12/31/26", TODAY)[0] == date(1926, 12, 31)
    assert validate_dob("12/04/26", TODAY)[0] == date(2026, 12, 4)  # today itself is fine


def test_two_digit_feb_29_uses_leap_century():
    assert validate_dob("02/29/04", TODAY)[0] == date(2004, 2, 29)
    value, issues = validate_dob("02/29/00", date(1999, 6, 1))  # 2000 is future, 1900 not leap
    assert value is None
    assert codes(issues) == [("error", "invalid_date")]


@pytest.mark.parametrize("raw", ["2/30/1990", "13/01/1990", "25/12/1990", "02/29/2023", "1990-02-30", "Feb 30, 1990"])
def test_impossible_dates_are_errors(raw):
    value, issues = validate_dob(raw, TODAY)
    assert value is None
    assert codes(issues) == [("error", "invalid_date")]


@pytest.mark.parametrize("raw", ["yesterday", "1990", "12/1990", "Smarch 5, 1990", "12051990", "5/12"])
def test_unparseable_dates_are_errors(raw):
    value, issues = validate_dob(raw, TODAY)
    assert value is None
    assert codes(issues) == [("error", "malformed")]


def test_future_dob_is_error():
    value, issues = validate_dob("12/05/2027", TODAY)
    assert value is None
    assert codes(issues) == [("error", "dob_in_future")]


def test_sample_dob_over_120_is_kept_with_warning():
    value, issues = validate_dob("12/05/1900", TODAY)
    assert value == date(1900, 12, 5)
    assert codes(issues) == [("warning", "age_over_120")]


def test_age_boundary():
    # Age is counted in whole years; the warning starts at 121.
    assert validate_dob("12/04/1906", TODAY)[1] == []  # turns 120 today
    assert validate_dob("12/05/1905", TODAY)[1] == []  # 120, turns 121 tomorrow
    assert codes(validate_dob("12/04/1905", TODAY)[1]) == [("warning", "age_over_120")]  # 121 today


def test_dob_missing():
    assert codes(validate_dob(None, TODAY)[1]) == [("error", "missing")]


# --- Names --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Marie", "Marie"),
        ("MARIE", "Marie"),
        ("O'BRIEN", "O'Brien"),
        ("JEAN-LUC", "Jean-Luc"),
        ("McDonald", "McDonald"),  # mixed case untouched
        ("de la Cruz", "de la Cruz"),
        ("José", "José"),
        ("ZOË", "Zoë"),
        ("Nguyễn", "Nguyễn"),
        ("Müller-Lüdenscheidt", "Müller-Lüdenscheidt"),
        ("J.", "J."),
        ("D’Angelo", "D'Angelo"),  # typographic apostrophe normalized
        ("  Mary   Ann ", "Mary Ann"),
        ("A", "A"),
    ],
)
def test_valid_names(raw, expected):
    assert validate_person_name(raw, "patient_first_name") == (expected, [])


@pytest.mark.parametrize("raw", ["J0hn", "Smith, John", "Ann (Mary)", "---", "Smith/Jones", "<script>", "a" * 101])
def test_invalid_names_are_errors(raw):
    value, issues = validate_person_name(raw, "patient_last_name")
    assert value is None
    assert codes(issues) == [("error", "malformed")]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Arjun Raj D.P.M", "Arjun Raj"),  # the sample
        ("Arjun Raj, DPM", "Arjun Raj"),
        ("Gregory House MD", "Gregory House"),
        ("Jane Doe, M.D., FACS", "Jane Doe"),
        ("Dr. Jane Doe", "Jane Doe"),
        ("Jane Q. Doe PA-C", "Jane Q. Doe"),
        ("Raj, Arjun", "Arjun Raj"),
        ("Raj, Arjun DPM", "Arjun Raj"),
        ("Anh Do", "Anh Do"),  # surname "Do" is not a DO credential
        ("Anh Do MD", "Anh Do"),
    ],
)
def test_strip_credentials(raw, expected):
    assert strip_credentials(raw) == expected


def test_provider_name_all_caps_fixed_after_stripping():
    assert validate_provider_name("ARJUN RAJ DPM") == ("Arjun Raj", [])


def test_provider_name_with_digits_is_error():
    value, issues = validate_provider_name("Dr. Smith #2")
    assert value is None
    assert codes(issues) == [("error", "malformed")]


def test_validate_field_unknown_field():
    with pytest.raises(ValueError):
        validate_field("ssn", "x")
