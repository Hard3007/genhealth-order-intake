"""PDF preflight with PyMuPDF: reject what we cannot process, and collect the text layer.

Extraction itself sends the original PDF bytes to the model; nothing is rendered here.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import pymupdf

PDF_MAGIC = b"%PDF-"

# A page counts as born-digital (its text layer can be trusted to contain what is
# printed) only if it has a real amount of text and is not mostly covered by an image.
# This keeps scanned pages that carry a small digital fax header, or an OCR layer
# under a page-sized scan, out of the not_found_in_text check.
MIN_TEXT_CHARS = 100
MAX_IMAGE_COVERAGE = 0.5


class PdfRejected(Exception):
    """The upload is not a PDF we can process. `reason` is safe to show and log."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class PageText:
    text: str
    is_digital: bool


@dataclass(frozen=True)
class PdfInfo:
    page_count: int
    pages: list[PageText]

    @property
    def has_text_layer(self) -> bool:
        return any(p.is_digital for p in self.pages)


def looks_like_pdf(data: bytes) -> bool:
    # The spec allows the header anywhere in the first 1024 bytes.
    return PDF_MAGIC in data[:1024]


def _image_coverage(page: pymupdf.Page) -> float:
    page_area = abs(page.rect)
    if page_area <= 0:
        return 0.0
    covered = 0.0
    for info in page.get_image_info():
        bbox = pymupdf.Rect(info["bbox"]) & page.rect
        covered += abs(bbox)
    return min(covered / page_area, 1.0)


def preflight(data: bytes, *, max_pages: int) -> PdfInfo:
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception:
        raise PdfRejected("The file is not a readable PDF") from None
    try:
        if doc.needs_pass or doc.is_encrypted:
            raise PdfRejected("The PDF is encrypted or password protected")
        if doc.page_count == 0:
            raise PdfRejected("The PDF has no pages")
        if doc.page_count > max_pages:
            raise PdfRejected(f"The PDF has more than {max_pages} pages")
        pages: list[PageText] = []
        for page in doc:
            text = page.get_text()
            chars = len(re.sub(r"\s", "", text))
            is_digital = chars >= MIN_TEXT_CHARS and _image_coverage(page) < MAX_IMAGE_COVERAGE
            pages.append(PageText(text=text, is_digital=is_digital))
        return PdfInfo(page_count=doc.page_count, pages=pages)
    except PdfRejected:
        raise
    except Exception:
        raise PdfRejected("The file is not a readable PDF") from None
    finally:
        doc.close()
