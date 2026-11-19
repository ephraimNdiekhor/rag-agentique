"""PDF de test générés à la volée avec PyMuPDF."""

import pymupdf


def text_pdf(pages: list[str]) -> bytes:
    doc = pymupdf.open()
    for content in pages:
        page = doc.new_page()
        page.insert_text((72, 72), content, fontsize=12)
    return doc.tobytes()


def blank_pdf(n_pages: int) -> bytes:
    doc = pymupdf.open()
    for _ in range(n_pages):
        doc.new_page()
    return doc.tobytes()


def table_pdf() -> bytes:
    """Tableau 3x3 dessiné (traits + texte dans les cellules)."""
    rows = [["Produit", "Prix", "Stock"], ["Pomme", "1.20", "40"], ["Poire", "2.50", "12"]]
    doc = pymupdf.open()
    page = doc.new_page()
    x0, y0, w, h = 72, 100, 120, 24
    for r, row in enumerate(rows):
        for c, cell in enumerate(row):
            rect = pymupdf.Rect(x0 + c * w, y0 + r * h, x0 + (c + 1) * w, y0 + (r + 1) * h)
            page.draw_rect(rect, color=(0, 0, 0))
            page.insert_text((rect.x0 + 4, rect.y1 - 7), cell, fontsize=11)
    return doc.tobytes()


def scanned_pdf(text: str) -> bytes:
    """Page = image du texte, sans couche texte (simule un scan)."""
    src = pymupdf.open()
    src_page = src.new_page(width=400, height=120)
    src_page.insert_text((20, 70), text, fontsize=32)
    png = src_page.get_pixmap(dpi=200).tobytes("png")

    doc = pymupdf.open()
    page = doc.new_page(width=400, height=120)
    page.insert_image(page.rect, stream=png)
    return doc.tobytes()
