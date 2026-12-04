from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.extraction.client import ExtractionError
from app.extraction.pdf import preflight
from app.main import create_app
from tests.conftest import register_and_login
from tests.pdf_factory import blank_pdf, encrypted_pdf, scanned_pdf, text_pdf

SAMPLES = Path(__file__).resolve().parents[2] / "samples"


def field(value, evidence=None, page=1):
    return {"value": value, "evidence": evidence if evidence is not None else value, "page": page if value else None}


def raw_output(**overrides):
    """Model output matching tests.pdf_factory.ORDER_LINES."""
    data = {
        "patient_first_name": field("Ada"),
        "patient_last_name": field("Lovelace"),
        "patient_dob": field("12/10/1980"),
        "provider_name": field("Grace Hopper"),
        "provider_npi": field("1234567893"),
        "notes": None,
    }
    data.update(overrides)
    return data


class FakeExtractionClient:
    def __init__(self, result=None, error: Exception | None = None):
        self.result = result if result is not None else raw_output()
        self.error = error
        self.calls: list[bytes] = []

    def extract(self, pdf_bytes: bytes):
        self.calls.append(pdf_bytes)
        if self.error is not None:
            raise self.error
        return self.result


@pytest.fixture()
def fake(app) -> FakeExtractionClient:
    client = FakeExtractionClient()
    app.state.extraction_client = client
    return client


def upload(client, data: bytes, filename: str = "order.pdf"):
    return client.post("/orders/upload", files={"file": (filename, data, "application/pdf")})


def issue_set(body):
    return {(i["field"], i["level"], i["code"]) for i in body["issues"]}


# --- happy path and field-level outcomes -------------------------------------------


def test_full_extraction(client, fake):
    pdf = text_pdf()
    r = upload(client, pdf, "Order 123.pdf")
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "complete"
    assert body["issues"] == []
    assert body["patient_first_name"] == "Ada"
    assert body["patient_last_name"] == "Lovelace"
    assert body["patient_dob"] == "1980-12-10"
    assert body["provider_name"] == "Grace Hopper"
    assert body["provider_npi"] == "1234567893"
    assert body["source_filename"] == "Order 123.pdf"
    assert body["page_count"] == 1
    assert fake.calls == [pdf]  # the original bytes go to the model
    assert client.get(f"/orders/{body['id']}").json() == body


def test_missing_dob(client, fake):
    fake.result = raw_output(patient_dob=field(None), notes="DOB not present on any page.")
    body = upload(client, text_pdf()).json()
    assert body["patient_dob"] is None
    assert issue_set(body) == {("patient_dob", "error", "missing")}
    assert body["status"] == "needs_review"
    assert body["extraction_notes"] == "DOB not present on any page."


def test_bad_checksum_npi_kept_with_warning(client, fake):
    lines = ["Patient Name: Ada Lovelace", "DOB: 12/10/1980", "Prescriber: Grace Hopper MD", "Prescriber NPI: 9182734556", "x" * 60]
    fake.result = raw_output(provider_npi=field("9182734556"))
    body = upload(client, text_pdf([lines])).json()
    assert body["provider_npi"] == "9182734556"
    assert issue_set(body) == {("provider_npi", "warning", "checksum_failed")}
    assert body["status"] == "needs_review"


def test_malformed_llm_value_becomes_null_error_not_422(client, fake):
    fake.result = raw_output(patient_first_name=field("A1a"), provider_npi=field("12345"))
    r = upload(client, scanned_pdf())
    assert r.status_code == 201
    body = r.json()
    assert body["patient_first_name"] is None
    assert body["provider_npi"] is None
    assert issue_set(body) == {
        ("patient_first_name", "error", "malformed"),
        ("provider_npi", "error", "malformed"),
    }


def test_values_normalized(client, fake):
    fake.result = raw_output(
        patient_first_name=field("ADA"),
        patient_last_name=field("LOVELACE"),
        provider_name=field("Grace Hopper, MD"),
        provider_npi=field("123-456-7893"),
    )
    body = upload(client, scanned_pdf()).json()
    assert (body["patient_first_name"], body["patient_last_name"]) == ("Ada", "Lovelace")
    assert body["provider_name"] == "Grace Hopper"
    assert body["provider_npi"] == "1234567893"
    assert body["status"] == "complete"


# --- text-layer check ---------------------------------------------------------------


def test_value_not_in_text_layer_is_nulled(client, fake):
    fake.result = raw_output(provider_npi=field("1245319599"), patient_last_name=field("Byron"))
    body = upload(client, text_pdf()).json()
    assert body["provider_npi"] is None
    assert body["patient_last_name"] is None
    assert issue_set(body) == {
        ("patient_last_name", "error", "not_found_in_text"),
        ("provider_npi", "error", "not_found_in_text"),
    }


def test_text_layer_match_tolerates_formatting_and_page_offsets(client, fake):
    page1 = ["Patient: LOVELACE, ADA", "Date of birth: Dec 10, 1980", "Ordering physician: Dr. Grace Hopper", "NPI 123 456 7893", "y" * 60]
    page2 = ["Clinical notes continue here. " * 5]
    fake.result = raw_output(
        patient_first_name=field("ADA", page=2),  # wrong page from the model
        patient_last_name=field("LOVELACE"),
        patient_dob=field("12/10/1980"),  # written differently in the text
        provider_npi=field("1234567893"),
    )
    body = upload(client, text_pdf([page1, page2])).json()
    assert body["issues"] == []
    assert body["patient_first_name"] == "Ada"
    assert body["patient_dob"] == "1980-12-10"


def test_scanned_page_with_digital_fax_header_skips_text_check(client, fake):
    info = preflight(scanned_pdf(), max_pages=50)
    assert not info.has_text_layer
    body = upload(client, scanned_pdf()).json()
    assert body["status"] == "complete"


# --- the real sample, with model output as written in the document ------------------


def test_sample_order_maps_to_expected_answer_key(client, fake):
    expected = json.loads((SAMPLES / "sample_expected.json").read_text())
    fake.result = raw_output(
        patient_first_name=field("Marie"),
        patient_last_name=field("Curie"),
        patient_dob=field("12/05/1900"),
        provider_name=field("Arjun Raj", evidence="Arjun Raj D.P.M"),
        provider_npi=field("9182734556"),
    )
    body = upload(client, (SAMPLES / "sample_order_fax.pdf").read_bytes(), "sample_order_fax.pdf").json()
    for key in ("patient_first_name", "patient_last_name", "patient_dob", "provider_name", "provider_npi"):
        assert body[key] == expected[key], key
    assert body["status"] == expected["expected_status"]
    assert sorted(f"{i['field']}: {i['code']}" for i in body["issues"]) == sorted(expected["expected_warnings"])
    assert body["page_count"] == 4


# --- bad model output and model errors ----------------------------------------------


@pytest.mark.parametrize(
    "garbage",
    [
        {"foo": 1},
        "not json at all",
        ["a", "b"],
        raw_output(provider_npi={"value": 1234567893, "evidence": None, "page": 1}),
        raw_output(patient_dob="12/10/1980"),
        {**raw_output(), "ssn": field("123-45-6789")},
    ],
)
def test_garbage_llm_output_is_502_and_saves_nothing(client, fake, garbage):
    fake.result = garbage
    r = upload(client, text_pdf())
    assert r.status_code == 502
    assert r.json()["detail"] == "Extraction failed: model output did not match the schema"
    assert client.get("/orders").json() == []


def test_model_timeout_maps_to_504(client, fake):
    fake.error = ExtractionError("model request timed out", status_code=504)
    assert upload(client, text_pdf()).status_code == 504
    assert client.get("/orders").json() == []


def test_unexpected_client_exception_is_502_without_details(client, fake):
    fake.error = RuntimeError("secret internal detail")
    r = upload(client, text_pdf())
    assert r.status_code == 502
    assert "secret" not in r.text


# --- upload checks ------------------------------------------------------------------


def test_non_pdf_upload_rejected(client, fake):
    assert upload(client, b"hello, I am a text file", "order.pdf").status_code == 415
    assert upload(client, b"", "order.pdf").status_code == 415
    assert upload(client, b"\x89PNG\r\n\x1a\n" + b"0" * 100, "scan.png").status_code == 415
    assert fake.calls == []


def test_encrypted_pdf_rejected(client, fake):
    r = upload(client, encrypted_pdf())
    assert r.status_code == 422
    assert "encrypted" in r.json()["detail"]
    assert fake.calls == []


def test_corrupt_pdf_rejected(client, fake):
    r = upload(client, b"%PDF-1.7\n this is not really a pdf \x00\x01")
    assert r.status_code == 422
    assert fake.calls == []


def test_page_limit(client, fake):
    assert upload(client, blank_pdf(50)).status_code == 201
    r = upload(client, blank_pdf(51))
    assert r.status_code == 422
    assert "more than 50 pages" in r.json()["detail"]


def test_size_limit(settings, tmp_path):
    small = replace(settings, max_upload_mb=1, database_url=f"sqlite:///{tmp_path / 'small.db'}")
    app = create_app(small)
    app.state.extraction_client = FakeExtractionClient()
    with TestClient(app) as c:
        c.headers.update(register_and_login(c, "size@example.com"))
        too_big = b"%PDF-1.7\n" + b"0" * (1024 * 1024)
        assert upload(c, too_big).status_code == 413
    app.state.engine.dispose()


def test_filename_is_sanitized(client, fake):
    body = upload(client, text_pdf(), "../../etc/passwd.pdf").json()
    assert body["source_filename"] == "passwd.pdf"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("C:\\scans\\fax.pdf", "fax.pdf"), ("bell\x07.pdf", "bell.pdf"), ("", None), (None, None), ("a" * 300 + ".pdf", "a" * 255)],
)
def test_safe_filename(raw, expected):
    from app.routers.orders import _safe_filename

    assert _safe_filename(raw) == expected


def test_upload_requires_auth(anon_client, fake):
    assert upload(anon_client, text_pdf()).status_code == 401


def test_missing_api_key_is_503_and_rest_of_app_works(client):
    r = upload(client, text_pdf())
    assert r.status_code == 503
    assert "ANTHROPIC_API_KEY" in r.json()["detail"]
    assert client.get("/orders").status_code == 200
    assert client.post("/orders", json={"patient_first_name": "Ada"}).status_code == 201
