"""Limpieza del texto para los fragmentos. El texto original de la página (PageText) no se modifica.

1. Quita encabezados y pies:
   - la línea donde se detectó el número de página impresa (PrintedPage.source_line);
   - entre las EDGE_LINES líneas superiores: las que son solo un número ("22 7") y las que se parecen
     a un encabezado que se repite (firma frecuente en la línea superior de >= min_repeats páginas).
     La firma conserva mayúsculas: un título de capítulo en minúsculas no se confunde con el encabezado.
2. Quita un número de página pegado tras una marca de corte al final de la página ("infor\\ufffe185").
3. Normaliza espacios y descarta líneas vacías.
4. Une palabras cortadas al final de línea (marca \\ufffe de PDFium o guion "-" tras letra, seguido de
   minúscula), también a través del salto de página. El resto de la palabra queda en la línea donde empieza.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from difflib import SequenceMatcher

from processor.extract import PageText
from processor.printed_page import Confidence, PrintedPage

SOFT_HYPHEN = "￾"  # marca que PDFium pone en las palabras cortadas al final de línea
EDGE_LINES = 2
MIN_REPEATS = 3
MIN_SIGNATURE_LEN = 4
SIMILARITY = 0.85

_BARE_NUMBER = re.compile(r"[\dOoIl ]{1,7}")
_LETTER_HYPHEN_END = re.compile(r"[^\W\d_]-$")
_SPACES = re.compile(r"\s+")


@dataclass(frozen=True)
class CleanLine:
    text: str
    source_index: int  # índice en PageText.lines
    top: float
    bottom: float
    left: float
    right: float


@dataclass(frozen=True)
class CleanPage:
    pdf_page: int
    lines: tuple[CleanLine, ...]
    removed: tuple[tuple[int, str], ...]  # (índice en PageText.lines, motivo)
    ends_with_hyphen: bool  # la última palabra quedó cortada y no se pudo unir

    @property
    def text(self) -> str:
        return "\n".join(line.text for line in self.lines)


def header_signature(text: str) -> str:
    """Firma de un encabezado: sin números, tildes ni puntuación; conserva mayúsculas."""
    decomposed = unicodedata.normalize("NFKD", text)
    letters = "".join(ch if ch.isalpha() or ch.isspace() else " " for ch in decomposed if not unicodedata.combining(ch))
    return _SPACES.sub(" ", letters).strip()


def _top_order(page: PageText) -> list[int]:
    return sorted(range(len(page.lines)), key=lambda i: page.lines[i].top)


def _frequent_signatures(pages: list[PageText], min_repeats: int) -> list[str]:
    counts: Counter[str] = Counter()
    for page in pages:
        order = _top_order(page)
        if order:
            sig = header_signature(page.lines[order[0]].text)
            if len(sig) >= MIN_SIGNATURE_LEN:
                counts[sig] += 1
    return [sig for sig, n in counts.items() if n >= min_repeats]


class _HeaderMatcher:
    def __init__(self, frequent: list[str]):
        self.frequent = frequent
        self.cache: dict[str, bool] = {}

    def __call__(self, text: str) -> bool:
        sig = header_signature(text)
        if len(sig) < MIN_SIGNATURE_LEN:
            return False
        if sig not in self.cache:
            self.cache[sig] = any(
                sig == f or SequenceMatcher(None, sig, f).ratio() >= SIMILARITY for f in self.frequent
            )
        return self.cache[sig]


def _removed_lines(page: PageText, info: PrintedPage, is_header) -> dict[int, str]:
    removed: dict[int, str] = {}
    # Línea del número de página: alta o inferida con lectura corregida ("13 O"); la manual no trae línea.
    if info.source_line is not None:
        removed[info.source_line] = "page_number_line"
    for i in _top_order(page)[:EDGE_LINES]:
        if i in removed:
            continue
        stripped = page.lines[i].text.strip()
        if _BARE_NUMBER.fullmatch(stripped) and any(ch.isdigit() for ch in stripped):
            removed[i] = "bare_number"
        elif is_header(page.lines[i].text):
            removed[i] = "running_header"
    return removed


def clean_pages(
    pages: list[PageText], printed: list[PrintedPage], min_repeats: int = MIN_REPEATS
) -> list[CleanPage]:
    if len(pages) != len(printed):
        raise ValueError("pages y printed deben tener la misma longitud")
    is_header = _HeaderMatcher(_frequent_signatures(pages, min_repeats))

    # Pasos 1–3: por página. Cada línea: [texto, índice de origen, página].
    flat: list[list] = []
    removed_by_page: list[tuple[tuple[int, str], ...]] = []
    for p_idx, (page, info) in enumerate(zip(pages, printed)):
        removed = _removed_lines(page, info, is_header)
        removed_by_page.append(tuple(sorted(removed.items())))
        kept = [i for i in range(len(page.lines)) if i not in removed]
        for k, i in enumerate(kept):
            text = _SPACES.sub(" ", page.lines[i].text).strip()
            if k == len(kept) - 1 and info.printed_page and text.endswith(SOFT_HYPHEN + info.printed_page):
                text = text[: -len(info.printed_page)]
            # Las marcas en medio de la línea son cortes que PDFium ya unió: se quitan.
            body, end = (text[:-1], SOFT_HYPHEN) if text.endswith(SOFT_HYPHEN) else (text, "")
            text = body.replace(SOFT_HYPHEN, "") + end
            if text:
                flat.append([text, i, p_idx])

    # Paso 4: unir palabras cortadas, en orden de lectura a través de las páginas.
    pending_hyphen: set[int] = set()
    for k in range(len(flat)):
        text = flat[k][0]
        soft = text.endswith(SOFT_HYPHEN)
        hard = bool(_LETTER_HYPHEN_END.search(text))
        if not (soft or hard):
            continue
        nxt = next((j for j in range(k + 1, len(flat)) if flat[j][0]), None)
        if nxt is not None and flat[nxt][0][0].islower():
            rest, _, remainder = flat[nxt][0].partition(" ")
            flat[k][0] = text[:-1] + rest
            flat[nxt][0] = remainder
        elif soft:
            flat[k][0] = text[:-1]
            pending_hyphen.add(k)

    # Reconstruir las páginas.
    lines_by_page: list[list[CleanLine]] = [[] for _ in pages]
    last_flat_index: dict[int, int] = {}
    for k, (text, i, p_idx) in enumerate(flat):
        if not text:
            continue
        src = pages[p_idx].lines[i]
        lines_by_page[p_idx].append(CleanLine(text, i, src.top, src.bottom, src.left, src.right))
        last_flat_index[p_idx] = k
    return [
        CleanPage(
            pdf_page=page.pdf_page,
            lines=tuple(lines_by_page[p_idx]),
            removed=removed_by_page[p_idx],
            ends_with_hyphen=last_flat_index.get(p_idx) in pending_hyphen,
        )
        for p_idx, page in enumerate(pages)
    ]
