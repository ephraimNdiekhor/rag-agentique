import shutil

import pymupdf
import pytesseract
import pytest

from app.core.config import settings
from app.services import ocr
from app.services.extraction import extract_pages
from tests.pdf_factory import scanned_pdf


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="binaire tesseract absent")
def test_scanned_pdf_triggers_real_ocr() -> None:
    """T-ING-02."""
    pages = extract_pages(scanned_pdf("Bonjour OCR"))
    assert len(pages) == 1
    assert pages[0].source == "ocr"
    assert "Bonjour" in pages[0].text


def test_ocr_logic_with_mocked_tesseract(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    def fake_image_to_string(image: object, lang: str) -> str:
        calls.append(lang)
        return "texte reconnu"

    monkeypatch.setattr(ocr.pytesseract, "image_to_string", fake_image_to_string)
    monkeypatch.setattr(settings, "ocr_dpi", 72)

    pages = extract_pages(scanned_pdf("peu importe"))

    assert pages[0].source == "ocr"
    assert pages[0].text == "texte reconnu"
    assert calls == [settings.ocr_languages]


def test_missing_tesseract_returns_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    def raise_not_found(*args: object, **kwargs: object) -> str:
        raise pytesseract.TesseractNotFoundError()

    monkeypatch.setattr(ocr.pytesseract, "image_to_string", raise_not_found)
    monkeypatch.setattr(settings, "ocr_dpi", 72)
    doc = pymupdf.open(stream=scanned_pdf("x"), filetype="pdf")
    assert ocr.ocr_page(doc[0]) == ""


def test_ocr_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "ocr_enabled", False)
    doc = pymupdf.open(stream=scanned_pdf("x"), filetype="pdf")
    assert ocr.ocr_page(doc[0]) == ""
