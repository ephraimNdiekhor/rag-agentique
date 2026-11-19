import logging

import pymupdf
import pytesseract
from PIL import Image

from app.core.config import settings

logger = logging.getLogger(__name__)


def ocr_page(page: pymupdf.Page) -> str:
    """Rasterise une page PyMuPDF puis la passe à Tesseract. Renvoie "" si OCR indisponible."""
    if not settings.ocr_enabled:
        return ""
    pix = page.get_pixmap(dpi=settings.ocr_dpi)
    image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    try:
        return pytesseract.image_to_string(image, lang=settings.ocr_languages)
    except pytesseract.TesseractNotFoundError:
        logger.warning("binaire tesseract introuvable : page %d laissée vide", page.number + 1)
        return ""
