"""Páginas de un resultado de búsqueda.

- Etiquetas para citar con la regla "mejor nulo que equivocado" (CLAUDE.md §12): una página
  inferida lleva su marca (y lo que se leyó, si hubo lectura); una sin número nunca muestra
  un número; "por verificar" se indica siempre.
- Posición dentro del fragmento → página: el texto del fragmento es el de sus tramos de
  página (``page_spans`` sobre ``pages.clean_text``) con otros separadores entre líneas
  (" " o "\\n\\n" en lugar de "\\n"). Los caracteres que no son espacio coinciden uno a uno
  (verificado en los 1.967 fragmentos de los dos libros), así que se cuentan esos.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Sequence

_WORD = re.compile(r"\w+")


@dataclass(frozen=True)
class PageRef:
    pdf_page: int
    printed_page: str | None
    confidence: str  # high, inferred, manual, none
    needs_review: bool = False
    raw: str | None = None
    # El OCR dejó líneas con tinta sin leer (migración 0017): puede faltar texto en la página. Es del
    # texto, no del número: no cambia is_sure ni la etiqueta de la página.
    ocr_review: bool = False

    @property
    def is_sure(self) -> bool:
        return self.printed_page is not None and self.confidence in ("high", "manual") and not self.needs_review


def page_label(page: PageRef) -> str:
    if page.printed_page is None or page.confidence == "none":
        label = f"sin página impresa (PDF {page.pdf_page})"
    elif page.confidence == "inferred":
        read = f"; se leyó «{page.raw}»" if page.raw and page.raw != page.printed_page else ""
        label = f"p. {page.printed_page} (inferida{read})"
    else:
        label = f"p. {page.printed_page}"
    if page.needs_review:
        label += " · por verificar"
    return label


def _is_consecutive_number(a: PageRef, b: PageRef) -> bool:
    return (
        b.pdf_page == a.pdf_page + 1
        and (a.printed_page or "").isdigit()
        and (b.printed_page or "").isdigit()
        and int(b.printed_page) == int(a.printed_page) + 1
    )


def pages_label(pages: Sequence[PageRef]) -> str:
    """Varias páginas: "pp. 44–45" solo si todas son seguras y seguidas; si no, una a una."""
    pages = list(pages)
    if not pages:
        return ""
    if (
        len(pages) > 1
        and all(p.is_sure for p in pages)
        and all(_is_consecutive_number(a, b) for a, b in zip(pages, pages[1:]))
    ):
        return f"pp. {pages[0].printed_page}–{pages[-1].printed_page}"
    return "; ".join(page_label(p) for p in pages)


def segment_regions(chunk_text: str, segments: Sequence[str]) -> list[tuple[int, int]]:
    """Tramo del fragmento que ocupa cada segmento de página (inicio, fin), en orden.

    El espacio que separa dos segmentos queda en el tramo anterior. Lanza ``ValueError`` si
    el texto sin espacios del fragmento no es el de los segmentos.
    """
    if "".join(chunk_text.split()) != "".join("".join(s.split()) for s in segments):
        raise ValueError("El texto del fragmento no coincide con el de sus páginas.")
    starts = []
    count = 0  # caracteres sin espacio de los segmentos anteriores
    positions = [i for i, ch in enumerate(chunk_text) if not ch.isspace()]
    for segment in segments:
        size = sum(1 for ch in segment if not ch.isspace())
        starts.append(positions[count] if size and count < len(positions) else None)
        count += size
    regions = []
    for i, start in enumerate(starts):
        if start is None:
            regions.append((0, 0))
            continue
        nxt = next((s for s in starts[i + 1 :] if s is not None), len(chunk_text))
        regions.append((start if i else 0, nxt))
    return regions


def pages_for_offsets(
    regions: Sequence[tuple[int, int]], pages: Sequence[PageRef], spans: Sequence[tuple[int, int]]
) -> list[PageRef]:
    """Páginas (en orden) en las que empieza alguno de los tramos ``spans``."""
    hit = set()
    for start, _ in spans:
        for i, (a, b) in enumerate(regions):
            if a <= start < b:
                hit.add(i)
                break
    return [pages[i] for i in sorted(hit)]


def word_spans(text: str) -> list[tuple[int, int]]:
    """Palabras del texto (letras y números), como tramos (inicio, fin)."""
    return [m.span() for m in _WORD.finditer(text)]


def is_overlap_duplicate(
    prev_text: str,
    prev_spans: Sequence[tuple[int, int]],
    next_text: str,
    next_spans: Sequence[tuple[int, int]],
    overlap: int,
) -> bool:
    """Dos fragmentos seguidos coinciden solo por el tramo que comparten.

    ``overlap`` es ``overlap_prev`` del segundo: sus primeros caracteres repiten el final del
    primero. Es repetido si todo lo resaltado en ambos cae dentro de ese tramo.
    """
    if overlap <= 0 or not prev_spans or not next_spans:
        return False
    tail = len(prev_text) - overlap
    return all(a >= tail for a, _ in prev_spans) and all(b <= overlap for _, b in next_spans)
