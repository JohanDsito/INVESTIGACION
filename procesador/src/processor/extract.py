"""Extracción de texto por página desde la capa de texto del PDF (pypdfium2, sin OCR).

El texto se devuelve tal como lo entrega PDFium (sin limpiar): la limpieza
(encabezados, guiones de corte, espacios) es un paso posterior.

Coordenadas normalizadas respecto a la caja visible de la página (cropbox):
0.0 = borde superior / izquierdo, 1.0 = borde inferior / derecho.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pypdfium2 as pdfium


@dataclass(frozen=True)
class Line:
    text: str
    top: float
    bottom: float
    left: float
    right: float


@dataclass(frozen=True)
class PageText:
    pdf_page: int  # 1-based
    text: str  # líneas unidas con "\n"
    lines: tuple[Line, ...]
    char_count: int  # caracteres que reporta PDFium (0 = sin capa de texto)
    width: float  # puntos PDF
    height: float


def _line_spans(text: str) -> list[tuple[int, int]]:
    """Rangos [inicio, fin) de cada línea; separadores: \\r\\n, \\n o \\r."""
    spans: list[tuple[int, int]] = []
    start = i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch in "\r\n":
            spans.append((start, i))
            if ch == "\r" and i + 1 < n and text[i + 1] == "\n":
                i += 1
            start = i + 1
        i += 1
    spans.append((start, n))
    return spans


def _clamp(value: float) -> float:
    return min(1.0, max(0.0, value))


def extract_page(page: pdfium.PdfPage, pdf_page: int) -> PageText:
    """Extrae una página ya abierta (pdf_page es 1-based)."""
    left, bottom, right, top = page.get_bbox()
    width, height = right - left, top - bottom
    textpage = page.get_textpage()
    try:
        char_count = textpage.count_chars()
        raw = textpage.get_text_range() if char_count else ""
        if len(raw) != char_count:  # salvaguarda: el índice de texto debe coincidir con el de caracteres
            raise ValueError(
                f"Página {pdf_page}: el texto ({len(raw)}) no coincide con los caracteres ({char_count})"
            )
        lines: list[Line] = []
        for start, end in _line_spans(raw):
            boxes = [textpage.get_charbox(i) for i in range(start, end) if not raw[i].isspace()]
            if not boxes:
                continue
            c_left = min(b[0] for b in boxes)
            c_bottom = min(b[1] for b in boxes)
            c_right = max(b[2] for b in boxes)
            c_top = max(b[3] for b in boxes)
            lines.append(
                Line(
                    text=raw[start:end],
                    top=_clamp((top - c_top) / height),
                    bottom=_clamp((top - c_bottom) / height),
                    left=_clamp((c_left - left) / width),
                    right=_clamp((c_right - left) / width),
                )
            )
    finally:
        textpage.close()
    return PageText(
        pdf_page=pdf_page,
        text="\n".join(line.text for line in lines),
        lines=tuple(lines),
        char_count=char_count,
        width=width,
        height=height,
    )


def iter_pages(path: str | Path) -> Iterator[PageText]:
    """Recorre el PDF página por página (no carga todo en memoria)."""
    pdf = pdfium.PdfDocument(str(path))
    try:
        for index in range(len(pdf)):
            page = pdf[index]
            try:
                yield extract_page(page, index + 1)
            finally:
                page.close()
    finally:
        pdf.close()


def page_count(path: str | Path) -> int:
    pdf = pdfium.PdfDocument(str(path))
    try:
        return len(pdf)
    finally:
        pdf.close()


def extract_pages(path: str | Path) -> list[PageText]:
    return list(iter_pages(path))
