"""¿La página necesita OCR?

- NO_TEXT: la capa de texto está vacía o casi vacía → se hace OCR.
- LOW_QUALITY: hay capa de texto, pero con muchos tokens que no parecen palabras ni números.
  Solo se informa; NO se re-procesa (p. ej. el OCR de ABBYY de *El oficio de sociólogo* se conserva).
- TEXT: capa de texto utilizable.
"""

from __future__ import annotations

import re
import string
from dataclasses import dataclass
from enum import Enum

from processor.extract import PageText

DEFAULT_MIN_CHARS = 10
DEFAULT_MIN_WORD_RATIO = 0.6

_EDGE_PUNCTUATION = string.punctuation + "¿¡«»“”‘’—–…·„￾"
_INNER_JOINERS = re.compile(r"[-￾'’]")
_NUMBER = re.compile(r"^\d+(?:[.,:\-–]\d+)*$")


class TextLayerStatus(str, Enum):
    TEXT = "text"
    NO_TEXT = "no_text"
    LOW_QUALITY = "low_quality"


@dataclass(frozen=True)
class OcrCheck:
    status: TextLayerStatus
    visible_chars: int  # caracteres que no son espacios
    word_ratio: float | None  # proporción de tokens que parecen palabras o números

    @property
    def needs_ocr(self) -> bool:
        return self.status is TextLayerStatus.NO_TEXT


def _is_plausible(token: str) -> bool:
    core = token.strip(_EDGE_PUNCTUATION)
    if not core:
        return False
    if _NUMBER.match(core):
        return True
    return _INNER_JOINERS.sub("", core).isalpha()


def check_page(
    page: PageText,
    min_chars: int = DEFAULT_MIN_CHARS,
    min_word_ratio: float = DEFAULT_MIN_WORD_RATIO,
) -> OcrCheck:
    tokens = page.text.split()
    visible = sum(len(t) for t in tokens)
    if visible < min_chars:
        ratio = None if not tokens else sum(map(_is_plausible, tokens)) / len(tokens)
        return OcrCheck(TextLayerStatus.NO_TEXT, visible, ratio)
    ratio = sum(map(_is_plausible, tokens)) / len(tokens)
    status = TextLayerStatus.LOW_QUALITY if ratio < min_word_ratio else TextLayerStatus.TEXT
    return OcrCheck(status, visible, ratio)
