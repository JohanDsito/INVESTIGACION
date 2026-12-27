"""Extracción de texto por página desde la capa de texto del PDF (pypdfium2, sin OCR).

El texto se devuelve tal como lo entrega PDFium (sin limpiar): la limpieza
(encabezados, guiones de corte, espacios) es un paso posterior.

El texto se arma carácter por carácter (FPDFText_GetUnicode), así que siempre está alineado con los
índices de los caracteres y sus cajas. Los códigos 0x80–0x9F, que algunos PDF usan con el sentido de
Windows-1252 (0x93 = “), se cambian por el carácter que se ve. Salvaguarda: el texto que devuelve
PDFium (get_text_range) debe ser el mismo, salvo esos caracteres cuando PDFium los deja fuera (el guion
de corte, 0x02 carácter a carácter, se escribe como U+FFFE, igual que en el texto de PDFium); si no,
la página no se puede leer de forma fiable (PageExtractionError) y el proceso la rehace con OCR.

Coordenadas normalizadas respecto a la caja visible de la página (cropbox):
0.0 = borde superior / izquierdo, 1.0 = borde inferior / derecho.
"""

from __future__ import annotations

from collections.abc import Collection, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c


class PageExtractionError(ValueError):
    """La capa de texto de una página no se puede leer de forma fiable."""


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


PDFIUM_HYPHEN_CODE = 0x02  # así marca PDFium el guion de corte de línea, carácter a carácter
PDFIUM_HYPHEN_TEXT = "\ufffe"  # y así lo escribe en su texto (FPDFText_GetText)


def pdfium_text_char(code: int) -> str:
    """El carácter tal como lo escribe PDFium en su texto: el 0x02 de corte de línea pasa a U+FFFE."""
    return PDFIUM_HYPHEN_TEXT if code == PDFIUM_HYPHEN_CODE else chr(code)


def c1_to_visible(code: int) -> str:
    """Carácter de un código; 0x80–0x9F se leen como Windows-1252 (0x93 → “) si tienen carácter."""
    if 0x80 <= code <= 0x9F:
        try:
            return bytes([code]).decode("cp1252")
        except UnicodeDecodeError:  # 0x81, 0x8D, 0x8F, 0x90 y 0x9D no tienen carácter en Windows-1252
            return chr(code)
    return chr(code)


def assemble_text(
    codes: Sequence[int], reference: str, excluded: Collection[int], pdf_page: int | None = None
) -> str:
    """Texto alineado con los índices de los caracteres.

    codes: el código de cada carácter (FPDFText_GetUnicode); reference: el texto de PDFium
    (get_text_range); excluded: los índices que PDFium dejó fuera de su texto.
    Las dos lecturas deben coincidir; la única diferencia admitida es un carácter 0x80–0x9F excluido.
    Los mensajes de error no llevan texto del documento.
    """
    where = f"Página {pdf_page}: " if pdf_page is not None else ""
    for i in sorted(excluded):
        if not 0x80 <= codes[i] <= 0x9F:
            raise PageExtractionError(
                f"{where}PDFium dejó fuera del texto el carácter {i + 1} (U+{codes[i]:04X}), que no es un código 0x80–0x9F"
            )
    kept = "".join(pdfium_text_char(code) for i, code in enumerate(codes) if i not in excluded)
    if kept != reference:
        diff = next((i for i, (a, b) in enumerate(zip(kept, reference)) if a != b), min(len(kept), len(reference)))
        raise PageExtractionError(
            f"{where}el texto de PDFium ({len(reference)} caracteres) no coincide con sus caracteres "
            f"({len(codes)}, {len(excluded)} excluidos); primera diferencia en la posición {diff + 1}"
        )
    return "".join(c1_to_visible(code) if 0x80 <= code <= 0x9F else pdfium_text_char(code) for code in codes)


def _page_text(textpage: pdfium.PdfTextPage, char_count: int, pdf_page: int) -> str:
    if not char_count:
        return ""
    codes = [pdfium_c.FPDFText_GetUnicode(textpage.raw, i) for i in range(char_count)]
    reference = textpage.get_text_range()
    excluded: set[int] = set()
    if len(reference) != char_count:
        excluded = {i for i in range(char_count) if pdfium_c.FPDFText_GetTextIndexFromCharIndex(textpage.raw, i) < 0}
    return assemble_text(codes, reference, excluded, pdf_page)


def extract_page(page: pdfium.PdfPage, pdf_page: int) -> PageText:
    """Extrae una página ya abierta (pdf_page es 1-based). PageExtractionError si no es fiable."""
    left, bottom, right, top = page.get_bbox()
    width, height = right - left, top - bottom
    textpage = page.get_textpage()
    try:
        char_count = textpage.count_chars()
        raw = _page_text(textpage, char_count, pdf_page)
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
