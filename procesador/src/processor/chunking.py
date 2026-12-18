"""Párrafos y fragmentos.

1. build_document: une las líneas limpias en un solo texto. Las líneas de un párrafo se unen con
   un espacio; los párrafos, con una línea en blanco ("\\n\\n"). Se recuerda de qué página y línea
   viene cada tramo de texto. Un párrafo nuevo empieza cuando:
   - la línea tiene sangría respecto del margen de la página (y la anterior no);
   - la línea anterior es corta y termina en puntuación de cierre;
   - hay un espacio vertical claramente mayor que el habitual en la página;
   - hay una página vacía en medio.
   Dos tramos a la misma altura (una línea visual partida) nunca abren párrafo.
2. chunk_document: corta el texto en fragmentos de hasta target_chars, en el mejor punto posible
   (fin de párrafo > fin de oración > fin de palabra), con un solapamiento de hasta overlap_chars
   que empieza, si se puede, en un inicio de oración.
   Cada fragmento guarda página inicial y final, del PDF e impresa (con su confianza).
"""

from __future__ import annotations

import bisect
import re
import statistics
from dataclasses import dataclass

from processor.cleaning import CleanLine, CleanPage
from processor.printed_page import Confidence, PrintedPage

PARAGRAPH_SEP = "\n\n"
INDENT_MIN = 0.012  # fracción del ancho de página
SHORT_LINE_MARGIN = 0.08  # una línea es "corta" si termina antes de (margen derecho - esto)
GAP_FACTOR = 2.5
GAP_EXTRA = 0.008
_CLOSING = re.compile(r"[.?!:…»\"”)]$")
_SENTENCE_START = re.compile(r"(?<=[.?!…»\"”])\s+(?=[¿¡\"«“(]?[A-ZÁÉÍÓÚÑÜ0-9])")
_WORD_START = re.compile(r"\s+(?=\S)")


@dataclass(frozen=True)
class ChunkConfig:
    target_chars: int = 1000
    overlap_chars: int = 200
    min_fill: float = 0.5  # no cortar antes de esta fracción del tamaño objetivo

    def __post_init__(self):
        if self.target_chars <= 0:
            raise ValueError("target_chars debe ser positivo")
        if not 0 <= self.overlap_chars < self.target_chars:
            raise ValueError("overlap_chars debe estar entre 0 y target_chars - 1")
        if not 0 < self.min_fill <= 1:
            raise ValueError("min_fill debe estar entre 0 y 1")


@dataclass(frozen=True)
class LineSpan:
    doc_start: int
    doc_end: int
    page_index: int  # posición en la lista de páginas
    pdf_page: int
    line_index: int  # posición en CleanPage.lines
    source_index: int  # posición en PageText.lines (texto original)
    page_char_start: int  # posición de la línea en CleanPage.text


@dataclass(frozen=True)
class Document:
    text: str
    spans: tuple[LineSpan, ...]
    paragraph_starts: tuple[int, ...]


@dataclass(frozen=True)
class PageSpan:
    pdf_page: int
    char_start: int  # en CleanPage.text
    char_end: int
    line_start: int  # índices en PageText.lines (para ubicar la zona en la página)
    line_end: int


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    index: int  # 1-based
    text: str
    doc_start: int
    doc_end: int
    overlap_prev: int  # caracteres del inicio que repiten el final del fragmento anterior
    pdf_page_start: int
    pdf_page_end: int
    printed_page_start: str | None
    printed_page_end: str | None
    printed_confidence_start: Confidence
    printed_confidence_end: Confidence
    page_spans: tuple[PageSpan, ...]


# ---------------------------------------------------------------- párrafos


def _quantile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    return ordered[int(q * (len(ordered) - 1))]


@dataclass(frozen=True)
class _PageLayout:
    left: float
    right: float
    gap_limit: float


def _layout(page: CleanPage) -> _PageLayout:
    lines = page.lines
    lefts = [l.left for l in lines]
    rights = [l.right for l in lines]
    gaps = [b.top - a.bottom for a, b in zip(lines, lines[1:]) if not _same_visual_line(a, b)]
    gaps = [g for g in gaps if g >= 0]
    median_gap = statistics.median(gaps) if gaps else 0.005
    return _PageLayout(
        left=_quantile(lefts, 0.25) if lefts else 0.0,
        right=_quantile(rights, 0.75) if rights else 1.0,
        gap_limit=max(GAP_FACTOR * median_gap, median_gap + GAP_EXTRA),
    )


def _same_visual_line(prev: CleanLine, cur: CleanLine) -> bool:
    return cur.top < prev.bottom - 0.002 and cur.left > prev.left


def _is_indented(line: CleanLine, layout: _PageLayout) -> bool:
    return line.left - layout.left > INDENT_MIN


def _ends_paragraph(line: CleanLine, layout: _PageLayout) -> bool:
    return line.right < layout.right - SHORT_LINE_MARGIN and bool(_CLOSING.search(line.text))


def _starts_paragraph(prev: CleanLine | None, cur: CleanLine, prev_layout, cur_layout, same_page: bool) -> bool:
    if prev is None:
        return True
    if same_page and _same_visual_line(prev, cur):
        return False
    if _ends_paragraph(prev, prev_layout):
        return True
    if _is_indented(cur, cur_layout) and (not same_page or cur.left - prev.left > INDENT_MIN):
        return True
    return same_page and cur.top - prev.bottom > cur_layout.gap_limit


def build_document(pages: list[CleanPage]) -> Document:
    parts: list[str] = []
    spans: list[LineSpan] = []
    paragraph_starts: list[int] = []
    pos = 0
    prev: CleanLine | None = None
    prev_layout: _PageLayout | None = None
    gap_page = False
    for p_idx, page in enumerate(pages):
        if not page.lines:
            gap_page = True
            continue
        layout = _layout(page)
        page_char = 0
        for l_idx, line in enumerate(page.lines):
            same_page = l_idx > 0
            new_par = gap_page or _starts_paragraph(prev, line, prev_layout, layout, same_page)
            if prev is not None:
                sep = PARAGRAPH_SEP if new_par else " "
                parts.append(sep)
                pos += len(sep)
            if new_par:
                paragraph_starts.append(pos)
            parts.append(line.text)
            spans.append(
                LineSpan(pos, pos + len(line.text), p_idx, page.pdf_page, l_idx, line.source_index, page_char)
            )
            pos += len(line.text)
            page_char += len(line.text) + 1  # CleanPage.text une las líneas con "\n"
            prev, prev_layout, gap_page = line, layout, False
    return Document("".join(parts), tuple(spans), tuple(paragraph_starts))


# ---------------------------------------------------------------- fragmentos


def _boundaries(doc: Document) -> tuple[list[int], list[int], list[int]]:
    paragraphs = sorted(set(doc.paragraph_starts) - {0})
    sentences = sorted({m.end() for m in _SENTENCE_START.finditer(doc.text)} | set(paragraphs))
    words = sorted({m.end() for m in _WORD_START.finditer(doc.text)})
    return paragraphs, sentences, words


def _last_in(points: list[int], low: int, high: int) -> int | None:
    """Mayor punto en (low, high]."""
    i = bisect.bisect_right(points, high) - 1
    return points[i] if i >= 0 and points[i] > low else None


def _first_in(points: list[int], low: int, high: int) -> int | None:
    """Menor punto en [low, high)."""
    i = bisect.bisect_left(points, low)
    return points[i] if i < len(points) and points[i] < high else None


def _rstrip_end(text: str, start: int, end: int) -> int:
    while end > start and text[end - 1].isspace():
        end -= 1
    return end


def _page_spans(doc: Document, starts: list[int], start: int, end: int) -> tuple[PageSpan, ...]:
    """starts: doc_start de cada LineSpan (precalculado, en orden)."""
    first = max(0, bisect.bisect_right(starts, start) - 1)
    out: dict[int, list] = {}
    for span in doc.spans[first:]:
        if span.doc_start >= end:
            break
        if span.doc_end <= start:
            continue
        a = span.page_char_start + max(0, start - span.doc_start)
        b = span.page_char_start + min(span.doc_end, end) - span.doc_start
        if span.page_index not in out:
            out[span.page_index] = [span.pdf_page, a, b, span.source_index, span.source_index]
        else:
            entry = out[span.page_index]
            entry[2] = b
            entry[4] = span.source_index
    return tuple(PageSpan(*v) for _, v in sorted(out.items()))


def chunk_document(
    doc: Document, printed: list[PrintedPage], config: ChunkConfig = ChunkConfig(), doc_id: str = "DOC"
) -> list[Chunk]:
    text = doc.text
    if not text.strip():
        return []
    by_pdf_page = {p.pdf_page: p for p in printed}
    paragraphs, sentences, words = _boundaries(doc)
    target, overlap = config.target_chars, config.overlap_chars

    ranges: list[tuple[int, int]] = []
    start = 0
    while start < len(text):
        if len(text) - start <= target:
            ranges.append((start, _rstrip_end(text, start, len(text))))
            break
        low, limit = start + int(target * config.min_fill), start + target
        cut = (
            _last_in(paragraphs, low, limit)
            or _last_in(sentences, low, limit)
            or _last_in(words, start, limit)
            or limit
        )
        end = _rstrip_end(text, start, cut)
        if end <= start:  # solo espacios: forzar avance
            end = cut
        ranges.append((start, end))
        nxt = cut
        if overlap:
            window = max(start + 1, cut - overlap)
            nxt = _first_in(sentences, window, cut) or _first_in(words, window, cut) or cut
        start = nxt
        while start < len(text) and text[start].isspace():
            start += 1

    chunks: list[Chunk] = []
    prev_end = 0
    span_starts = [s.doc_start for s in doc.spans]
    for i, (a, b) in enumerate(ranges, start=1):
        spans = _page_spans(doc, span_starts, a, b)
        first_page, last_page = spans[0].pdf_page, spans[-1].pdf_page
        p_first, p_last = by_pdf_page.get(first_page), by_pdf_page.get(last_page)
        chunks.append(
            Chunk(
                chunk_id=f"{doc_id}-{i:05d}",
                index=i,
                text=text[a:b],
                doc_start=a,
                doc_end=b,
                overlap_prev=max(0, prev_end - a) if i > 1 else 0,
                pdf_page_start=first_page,
                pdf_page_end=last_page,
                printed_page_start=p_first.printed_page if p_first else None,
                printed_page_end=p_last.printed_page if p_last else None,
                printed_confidence_start=p_first.confidence if p_first else Confidence.NONE,
                printed_confidence_end=p_last.confidence if p_last else Confidence.NONE,
                page_spans=spans,
            )
        )
        prev_end = b
    return chunks


def chunk_pages(
    pages: list[CleanPage], printed: list[PrintedPage], config: ChunkConfig = ChunkConfig(), doc_id: str = "DOC"
) -> list[Chunk]:
    return chunk_document(build_document(pages), printed, config, doc_id)
