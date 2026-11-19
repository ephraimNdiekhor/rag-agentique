from dataclasses import dataclass
from typing import Literal

PageSource = Literal["text", "ocr"]


@dataclass
class PageContent:
    page_number: int  # 1-based
    text: str
    source: PageSource
