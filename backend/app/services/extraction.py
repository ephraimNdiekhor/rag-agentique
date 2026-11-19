import logging
from collections.abc import Callable

import pymupdf

from app.core.config import settings
from app.domain.page import PageContent
from app.services.ocr import ocr_page

logger = logging.getLogger(__name__)

OcrFn = Callable[[pymupdf.Page], str]


class ExtractionError(Exception):
    """Erreur définitive : le worker ne rejoue pas."""

    code = "EXTRACTION_ERROR"
    permanent = True


class CorruptPdf(ExtractionError):
    code = "CORRUPT_PDF"


class PageLimitExceeded(ExtractionError):
    code = "PAGE_LIMIT"


def extract_pages(data: bytes, ocr: OcrFn = ocr_page) -> list[PageContent]:
    """Texte page par page ; OCR seulement sur les pages sans texte exploitable.

    Limite connue : get_text("text") restitue le contenu des tableaux cellule par
    cellule (ordre de lecture), sans leur structure lignes/colonnes. Best-effort.
    """
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise CorruptPdf("Impossible d'ouvrir le PDF.") from exc

    with doc:
        if doc.page_count == 0:
            raise CorruptPdf("PDF sans page.")
        if doc.page_count > settings.max_pages:
            raise PageLimitExceeded(
                f"{doc.page_count} pages, maximum autorisé : {settings.max_pages}."
            )

        pages: list[PageContent] = []
        for index in range(doc.page_count):
            try:
                page = doc.load_page(index)
                text = page.get_text("text")
            except Exception as exc:
                raise CorruptPdf(f"Page {index + 1} illisible.") from exc

            if len(text.strip()) >= settings.min_chars_for_text:
                pages.append(PageContent(page_number=index + 1, text=text, source="text"))
            else:
                pages.append(PageContent(page_number=index + 1, text=ocr(page), source="ocr"))
        return pages
