"""Build small PDFs for tests with PyMuPDF."""

from __future__ import annotations

import pymupdf

ORDER_LINES = [
    "Prescription - Standard Written Order",
    "Patient Name: Ada Lovelace",
    "Patient Date of Birth: 12/10/1980",
    "Prescriber: Grace Hopper MD",
    "Prescriber NPI: 1234567893",
    "Prescriber Phone: 617-555-0100",
    "Item: L3020 Custom Molded Longitudinal Arch Support, qty 2",
]


def text_pdf(pages: list[list[str]] | None = None) -> bytes:
    """A born-digital PDF: one page per list of lines."""
    doc = pymupdf.open()
    for lines in pages or [ORDER_LINES]:
        page = doc.new_page()
        y = 72
        for line in lines:
            page.insert_text((72, y), line, fontsize=11)
            y += 18
    data = doc.tobytes()
    doc.close()
    return data


def scanned_pdf(lines: list[str] | None = None, fax_header: str | None = "FAX SERVER 2/1/2024 4:47:32PM PAGE 1/1") -> bytes:
    """A 'scanned' PDF: the order as a full-page image, with an optional digital fax header on top."""
    src = pymupdf.open(stream=text_pdf([lines or ORDER_LINES]), filetype="pdf")
    pix = src[0].get_pixmap(dpi=100)
    src.close()
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_image(page.rect, pixmap=pix)
    if fax_header:
        page.insert_text((72, 20), fax_header, fontsize=8)
    data = doc.tobytes()
    doc.close()
    return data


def blank_pdf(page_count: int) -> bytes:
    doc = pymupdf.open()
    for _ in range(page_count):
        doc.new_page()
    data = doc.tobytes()
    doc.close()
    return data


def encrypted_pdf() -> bytes:
    doc = pymupdf.open(stream=text_pdf(), filetype="pdf")
    data = doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="secret", owner_pw="owner-secret")
    doc.close()
    return data
