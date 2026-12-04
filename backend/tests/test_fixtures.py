"""Offline checks of the eval fixtures and the eval script's comparison logic (no API calls)."""

from __future__ import annotations

import importlib.util
import json
import sys
from datetime import date
from pathlib import Path

import pytest

from app.extraction.pdf import preflight
from app.extraction.validators import npi_checksum_ok
from app.models import Order

BACKEND = Path(__file__).resolve().parents[1]
FIXTURES = BACKEND / "tests" / "fixtures"


def load_eval():
    spec = importlib.util.spec_from_file_location("eval_extraction", BACKEND / "scripts" / "eval_extraction.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses resolve annotations via sys.modules
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def ev():
    return load_eval()


def test_discover_pairs_every_answer_key_with_one_pdf(ev):
    cases = {c.name: c for c in ev.discover(ev.DEFAULT_DIRS)}
    assert set(cases) == {"scanned_fax.pdf", "multipage_packet.pdf", "supplier_npi.pdf", "no_dob.pdf", "sample_order_fax.pdf"}
    assert cases["sample_order_fax.pdf"].expected["provider_npi"] == "9182734556"


@pytest.mark.parametrize(
    ("name", "pages", "scanned"),
    [("scanned_fax", 1, True), ("multipage_packet", 4, False), ("supplier_npi", 1, False), ("no_dob", 1, True)],
)
def test_fixture_shape(name, pages, scanned):
    info = preflight((FIXTURES / f"{name}.pdf").read_bytes(), max_pages=50)
    assert info.page_count == pages
    assert info.has_text_layer is not scanned


@pytest.mark.parametrize("key", sorted(FIXTURES.glob("*_expected.json")), ids=lambda p: p.name)
def test_fixture_answer_keys_use_valid_npis(key):
    expected = json.loads(key.read_text())
    assert npi_checksum_ok(expected["provider_npi"])
    assert expected["expected_warnings"] == []


def test_supplier_fixture_has_two_different_npis_in_text():
    text = preflight((FIXTURES / "supplier_npi.pdf").read_bytes(), max_pages=50).pages[0].text
    expected = json.loads((FIXTURES / "supplier_npi_expected.json").read_text())
    assert expected["provider_npi"] in text
    assert "Supplier NPI:" in text


def test_compare_flags_mismatches(ev):
    expected = json.loads((BACKEND.parent / "samples" / "sample_expected.json").read_text())
    order = Order(
        patient_first_name="Marie",
        patient_last_name="Curie",
        patient_dob=date(1900, 12, 5),
        provider_name="Gregory House",  # wrong provider
        provider_npi="9182734556",
        status="needs_review",
        issues=[{"field": "patient_dob", "level": "warning", "code": "age_over_120", "message": ""}],
    )
    rows = {name: ok for name, *_, ok in ev.compare(order, expected)}
    assert rows["patient_dob"] and rows["provider_npi"] and rows["status"]
    assert not rows["provider_name"]
    assert not rows["issues"]  # checksum_failed warning missing
