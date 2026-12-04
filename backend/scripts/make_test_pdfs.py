"""Generate synthetic DME order fixtures in backend/tests/fixtures/.

All people, practices and numbers are invented. NPIs are Luhn-valid (80840 prefix).
Each fixture gets <name>.pdf and <name>_expected.json in the format of
samples/sample_expected.json, plus "expected_errors" (error issues, "field: code").

Deterministic: random noise uses a fixed seed, so re-running produces the same files.

Usage (from backend/):  .venv/bin/python scripts/make_test_pdfs.py
"""

from __future__ import annotations

import json
import random
import sys
from collections.abc import Callable
from pathlib import Path

import pymupdf

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app.extraction.validators import npi_checksum_ok  # noqa: E402

OUT_DIR = BACKEND_DIR / "tests" / "fixtures"
LETTER = (612, 792)
BLACK = (0, 0, 0)
GRAY = (0.45, 0.45, 0.45)


def npi(base9: str) -> str:
    """Append the CMS check digit to a 9-digit NPI base."""
    for check in "0123456789":
        if npi_checksum_ok(base9 + check):
            return base9 + check
    raise ValueError(base9)


# --- drawing helpers ----------------------------------------------------------------


class Pen:
    """Writes lines of text down a page."""

    def __init__(self, page: pymupdf.Page, x: float = 60, y: float = 60) -> None:
        self.page, self.x, self.y = page, x, y

    def text(self, s: str, size: float = 10.5, bold: bool = False, gap: float = 6, x: float | None = None, color=BLACK) -> None:
        self.page.insert_text((self.x if x is None else x, self.y), s, fontsize=size, fontname="hebo" if bold else "helv", color=color)
        self.y += size + gap

    def pair(self, label: str, value: str, x: float | None = None, size: float = 10.5) -> None:
        x0 = self.x if x is None else x
        self.page.insert_text((x0, self.y), label, fontsize=size, fontname="hebo")
        width = pymupdf.get_text_length(label, fontname="hebo", fontsize=size)
        self.page.insert_text((x0 + width + 4, self.y), value, fontsize=size, fontname="helv")
        self.y += size + 6

    def rule(self, gap: float = 12) -> None:
        self.page.draw_line((self.x, self.y - 6), (LETTER[0] - self.x, self.y - 6), color=GRAY, width=0.7)
        self.y += gap

    def skip(self, dy: float) -> None:
        self.y += dy


def scribble(page: pymupdf.Page, x: float, y: float, seed: int) -> None:
    """A hand-drawn-looking signature."""
    rnd = random.Random(seed)
    pts, cx = [], x
    for _ in range(14):
        cx += rnd.uniform(6, 14)
        pts.append((cx, y + rnd.uniform(-14, 10)))
    page.draw_polyline(pts, color=BLACK, width=1.3)
    page.draw_bezier((x + 10, y + 6), (x + 40, y - 30), (x + 70, y + 30), (cx + 10, y - 4), color=BLACK, width=1.1)


def fax_header(page: pymupdf.Page, page_no: int, total: int, sender: str = "LAKESHORE ORTHO") -> None:
    page.insert_text((70, 24), f"11/02/2026  09:14   FROM: {sender}   (312) 555-0147      PAGE {page_no}/{total}", fontsize=8, fontname="cour")


# --- scan simulation ----------------------------------------------------------------


def to_scanned(src: pymupdf.Document, *, angle: float, noise: float, seed: int, dpi: int = 200) -> pymupdf.Document:
    """Image-only copy of `src`: rotated, rendered to grayscale at `dpi`, with fax noise."""
    rnd = random.Random(seed)
    out = pymupdf.open()
    for pno in range(src.page_count):
        tmp = pymupdf.open()
        tpage = tmp.new_page(width=LETTER[0], height=LETTER[1])
        tpage.show_pdf_page(tpage.rect, src, pno, rotate=angle)
        pix = tpage.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
        w, h = pix.width, pix.height
        buf = bytearray(pix.samples)
        # Salt-and-pepper speckle.
        for _ in range(int(w * h * noise)):
            buf[rnd.randrange(w * h)] = 0 if rnd.random() < 0.6 else 255
        # Toner dropout: faint horizontal streaks.
        for _ in range(3):
            row = rnd.randrange(h)
            for col in range(w):
                i = row * w + col
                buf[i] = min(255, buf[i] + 90)
        # Ink bleed: darken random short runs next to dark pixels.
        for _ in range(int(w * h * noise / 4)):
            i = rnd.randrange(w * h - 2)
            if buf[i] < 100:
                buf[i + 1] = buf[i + 2] = 40
        noisy = pymupdf.Pixmap(pymupdf.csGRAY, w, h, bytes(buf), False)
        page = out.new_page(width=LETTER[0], height=LETTER[1])
        page.insert_image(page.rect, pixmap=noisy)
        tmp.close()
    return out


# --- fixtures -----------------------------------------------------------------------


def fixture_scanned_fax() -> tuple[pymupdf.Document, dict]:
    """1. One-page order, scanned at 200 DPI grayscale, rotated 1.5 degrees, noisy, image-only."""
    provider_npi = npi("152839476")
    doc = pymupdf.open()
    page = doc.new_page(width=LETTER[0], height=LETTER[1])
    fax_header(page, 1, 1, sender="RIVERBEND FAMILY MED")
    pen = Pen(page, y=70)
    pen.text("RIVERBEND FAMILY MEDICINE", size=15, bold=True)
    pen.text("4410 Alder Creek Rd, Suite 2  -  Springfield, IL 62704  -  Tel (217) 555-0193", size=8.5, color=GRAY)
    pen.skip(14)
    pen.text("DME ORDER / DETAILED WRITTEN ORDER", size=13, bold=True)
    pen.rule()
    pen.pair("Patient Name:", "Elena Vasquez-Moreau")
    pen.pair("Date of Birth:", "03/14/1958")
    pen.pair("Address:", "88 Larkspur Ln, Springfield, IL 62702")
    pen.pair("Phone:", "(217) 555-0168")
    pen.skip(8)
    pen.pair("Diagnosis:", "M17.11 Unilateral primary osteoarthritis, right knee")
    pen.pair("Item:", "E0143 Walker, folding, wheeled, adjustable  -  Qty 1")
    pen.pair("Length of need:", "99 months")
    pen.skip(10)
    pen.rule()
    pen.pair("Ordering Physician:", "Desmond Okafor, DO")
    pen.pair("NPI:", provider_npi)
    pen.pair("Phone:", "(217) 555-0193      Fax: (217) 555-0194")
    pen.skip(30)
    scribble(page, 70, pen.y, seed=11)
    pen.skip(14)
    pen.text("Physician Signature                                        Date: 10/28/2026", size=9)
    scanned = to_scanned(doc, angle=1.5, noise=0.012, seed=1)
    expected = {
        "patient_first_name": "Elena",
        "patient_last_name": "Vasquez-Moreau",
        "patient_dob": "1958-03-14",
        "provider_name": "Desmond Okafor",
        "provider_npi": provider_npi,
        "expected_status": "complete",
        "expected_warnings": [],
        "expected_errors": [],
    }
    return scanned, expected


def fixture_multipage_packet() -> tuple[pymupdf.Document, dict]:
    """2. Four pages: fax cover, clinic notes (with a referring physician + NPI), order on
    page 3 ("LAST, FIRST" in caps, month-name DOB), signature page. Born-digital."""
    ordering_npi = npi("167204953")
    referring_npi = npi("183920571")
    doc = pymupdf.open()

    # Page 1: fax cover sheet.
    page = doc.new_page(width=LETTER[0], height=LETTER[1])
    fax_header(page, 1, 4)
    pen = Pen(page, y=90)
    pen.text("FAX", size=36, bold=True)
    pen.skip(10)
    pen.pair("To:", "Bayview Medical Supply - Intake")
    pen.pair("Fax:", "(312) 555-0110")
    pen.pair("From:", "Lakeshore Orthopedics & Sports Medicine")
    pen.pair("Fax:", "(312) 555-0147      Phone: (312) 555-0146")
    pen.pair("Date:", "11/02/2026")
    pen.pair("Pages:", "4 (including cover)")
    pen.pair("Re:", "DME order - knee brace")
    pen.skip(20)
    pen.text("CONFIDENTIALITY NOTICE: This facsimile contains protected health information", size=8.5)
    pen.text("intended only for the recipient named above. If you received it in error, call us.", size=8.5)

    # Page 2: clinic notes.
    page = doc.new_page(width=LETTER[0], height=LETTER[1])
    fax_header(page, 2, 4)
    pen = Pen(page, y=70)
    pen.text("Office Visit Note", size=15, bold=True)
    pen.rule()
    pen.pair("Visit date:", "10/27/2026")
    pen.pair("Referring physician:", "Tobias Wren, MD (NPI " + referring_npi + ")")
    pen.pair("Seen by:", "Lucia Bergstrom, MD")
    pen.skip(6)
    for line in [
        "HPI: 77 y/o female with progressive medial right knee pain and instability for 2 years.",
        "Failed 8 weeks of physical therapy and NSAIDs. Uses a cane for longer distances.",
        "Exam: varus alignment, medial joint line tenderness, mild effusion, ROM 5-110 degrees.",
        "Imaging: Kellgren-Lawrence grade 3 medial compartment OA, right knee.",
        "Plan: prescribe unloader knee orthosis. Follow up in 6 weeks.",
    ]:
        pen.text(line, size=10)

    # Page 3: the order.
    page = doc.new_page(width=LETTER[0], height=LETTER[1])
    fax_header(page, 3, 4)
    pen = Pen(page, y=70)
    pen.text("STANDARD WRITTEN ORDER", size=14, bold=True)
    pen.rule()
    pen.pair("PATIENT:", "OKONKWO, AMARA")
    pen.pair("DATE OF BIRTH:", "July 22, 1949")
    pen.pair("MRN:", "LK-0048213")
    pen.pair("INSURANCE ID:", "MBI 4TR9-QW2-KM71")
    pen.skip(8)
    pen.pair("ITEM:", "L1851 Knee orthosis, single upright, unloader, prefabricated - right")
    pen.pair("DIAGNOSIS:", "M17.11")
    pen.pair("ORDER DATE:", "10/27/2026")
    pen.skip(8)
    pen.pair("ORDERING PHYSICIAN:", "Lucia Bergstrom, MD")
    pen.pair("NPI:", ordering_npi)
    pen.pair("PRACTICE:", "Lakeshore Orthopedics & Sports Medicine, 900 N Clark St, Chicago, IL 60610")

    # Page 4: signature page.
    page = doc.new_page(width=LETTER[0], height=LETTER[1])
    fax_header(page, 4, 4)
    pen = Pen(page, y=90)
    pen.text("PHYSICIAN ATTESTATION", size=13, bold=True)
    pen.text("I certify that the item ordered is medically necessary for this patient.", size=10)
    pen.skip(40)
    scribble(page, 70, pen.y, seed=22)
    pen.skip(14)
    pen.text("Signature: Lucia Bergstrom, MD                         Date: 10/27/2026", size=10)

    expected = {
        "patient_first_name": "Amara",
        "patient_last_name": "Okonkwo",
        "patient_dob": "1949-07-22",
        "provider_name": "Lucia Bergstrom",
        "provider_npi": ordering_npi,
        "expected_status": "complete",
        "expected_warnings": [],
        "expected_errors": [],
    }
    return doc, expected


def fixture_supplier_npi() -> tuple[pymupdf.Document, dict]:
    """3. Supplier letterhead with the supplier's own NPI, plus a different ordering
    provider NPI in the body. Born-digital."""
    supplier_npi = npi("120938475")
    ordering_npi = npi("141592653")
    doc = pymupdf.open()
    page = doc.new_page(width=LETTER[0], height=LETTER[1])
    pen = Pen(page, y=55)
    pen.text("BAYVIEW MEDICAL SUPPLY, LLC", size=16, bold=True)
    pen.text(f"Supplier NPI: {supplier_npi}   |   PTAN: BV-22817   |   Tel (312) 555-0110   |   Fax (312) 555-0111", size=8.5, color=GRAY)
    pen.text("Prepared by: Jordan Pike, Intake Coordinator", size=8.5, color=GRAY)
    pen.rule(gap=18)
    pen.text("Physician Order - Continuous Positive Airway Pressure", size=13, bold=True)
    pen.skip(6)
    pen.pair("Patient:", "Samuel Whitlock")
    pen.pair("DOB:", "11/30/1971")
    pen.pair("Phone:", "(773) 555-0122")
    pen.skip(6)
    pen.pair("Items:", "E0601 CPAP device; A7030 full face mask; A7037 tubing")
    pen.pair("Settings:", "CPAP 9 cm H2O, heated humidifier")
    pen.pair("Diagnosis:", "G47.33 Obstructive sleep apnea (AHI 31)")
    pen.skip(10)
    pen.rule()
    pen.pair("Ordering Provider:", "Mei-Ling Hargrove, NP")
    pen.pair("Provider NPI:", ordering_npi)
    pen.pair("Clinic:", "North Shore Sleep Center, 2200 Sheridan Rd, Evanston, IL 60201")
    pen.skip(30)
    scribble(page, 70, pen.y, seed=33)
    pen.skip(14)
    pen.text("Ordering provider signature                               Date: 11/01/2026", size=9)
    expected = {
        "patient_first_name": "Samuel",
        "patient_last_name": "Whitlock",
        "patient_dob": "1971-11-30",
        "provider_name": "Mei-Ling Hargrove",
        "provider_npi": ordering_npi,
        "expected_status": "complete",
        "expected_warnings": [],
        "expected_errors": [],
    }
    return doc, expected


def fixture_no_dob() -> tuple[pymupdf.Document, dict]:
    """4. Order with no date of birth anywhere (other dates present). Scanned, mild skew."""
    provider_npi = npi("198765432")
    doc = pymupdf.open()
    page = doc.new_page(width=LETTER[0], height=LETTER[1])
    fax_header(page, 1, 1, sender="PRAIRIE PULMONARY")
    pen = Pen(page, y=70)
    pen.text("PRAIRIE PULMONARY ASSOCIATES", size=15, bold=True)
    pen.text("1200 W Main St - Urbana, IL 61801 - Tel (217) 555-0175", size=8.5, color=GRAY)
    pen.skip(14)
    pen.text("Oxygen Order", size=13, bold=True)
    pen.rule()
    pen.pair("Patient:", "Rafael Dominguez")
    pen.pair("Member ID:", "XQ7740219")
    pen.pair("Visit Date:", "10/30/2026")
    pen.skip(6)
    pen.pair("Item:", "E1390 Oxygen concentrator, 2 LPM continuous, with portable E0431")
    pen.pair("Qualifying test:", "SpO2 86% on room air at rest, 10/30/2026")
    pen.pair("Diagnosis:", "J44.9 COPD")
    pen.skip(10)
    pen.rule()
    pen.pair("Prescriber:", "Ingrid Solberg, MD")
    pen.pair("NPI:", provider_npi)
    pen.skip(30)
    scribble(page, 70, pen.y, seed=44)
    pen.skip(14)
    pen.text("Prescriber signature                                       Date: 10/30/2026", size=9)
    scanned = to_scanned(doc, angle=-1.0, noise=0.006, seed=4)
    expected = {
        "patient_first_name": "Rafael",
        "patient_last_name": "Dominguez",
        "patient_dob": None,
        "provider_name": "Ingrid Solberg",
        "provider_npi": provider_npi,
        "expected_status": "needs_review",
        "expected_warnings": [],
        "expected_errors": ["patient_dob: missing"],
    }
    return scanned, expected


FIXTURES: dict[str, Callable[[], tuple[pymupdf.Document, dict]]] = {
    "scanned_fax": fixture_scanned_fax,
    "multipage_packet": fixture_multipage_packet,
    "supplier_npi": fixture_supplier_npi,
    "no_dob": fixture_no_dob,
}


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for name, build in FIXTURES.items():
        doc, expected = build()
        pdf_path = OUT_DIR / f"{name}.pdf"
        doc.save(pdf_path, garbage=4, deflate=True, no_new_id=True)
        doc.close()
        (OUT_DIR / f"{name}_expected.json").write_text(json.dumps(expected, indent=2) + "\n")
        print(f"wrote {pdf_path.relative_to(BACKEND_DIR)} ({pdf_path.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
