"""A multi-page PDF is read page by page (Tesseract path): text on page 2 must not be lost."""
import io

import pytest
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

import ocr_engine

pytestmark = pytest.mark.skipif(
    not (ocr_engine.TESSERACT_OK and ocr_engine.PDF_OK), reason="needs Tesseract and Poppler")


def make_pdf(pages):
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    for lines in pages:
        c.setFont("Helvetica-Bold", 28)
        y = 760
        for line in lines:
            c.drawString(60, y, line)
            y -= 60
        c.showPage()
    c.save()
    return buf.getvalue()


def test_lot_number_on_page_two_is_found():
    pdf = make_pdf([["ACME SYRINGE", "Manufacturer: Acme Medical Ltd"], ["LOT 5905558", "Rx Only"]])
    text = ocr_engine.extract_text(pdf, "application/pdf")
    assert "ACME" in text.upper()
    assert "5905558" in text
    assert ocr_engine.parse_fields(text)["Lot Number"] == "5905558"


def test_only_the_first_pages_are_read(monkeypatch):
    monkeypatch.setattr(ocr_engine, "MAX_PDF_PAGES", 2)
    pdf = make_pdf([["PAGE ONE TEXT"], ["PAGE TWO TEXT"], ["PAGE THREE TEXT"]])
    text = ocr_engine.extract_text(pdf, "application/pdf").upper()
    assert "ONE" in text and "TWO" in text and "THREE" not in text


def test_one_page_pdf_still_works():
    text = ocr_engine.extract_text(make_pdf([["HELLO LABEL"]]), "application/pdf")
    assert "HELLO" in text.upper()