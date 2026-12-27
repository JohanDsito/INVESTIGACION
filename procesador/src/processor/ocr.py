"""OCR de páginas sin capa de texto: pypdfium2 (página → imagen) + Tesseract (pytesseract).

Sin ocrmypdf ni Ghostscript. Además del texto se guardan las coordenadas de cada palabra
(image_to_data), en píxeles de la imagen renderizada, para poder resaltar más adelante
sobre la imagen de la página.
"""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
import pytesseract

from processor.extract import Line, PageText

DEFAULT_LANG = "spa+eng+fra"
DEFAULT_DPI = 300
_WINDOWS_DEFAULT_EXE = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")


class OcrUnavailableError(RuntimeError):
    """Tesseract o sus datos de idioma no están disponibles."""


@dataclass(frozen=True)
class OcrWord:
    text: str
    conf: float  # 0–100
    left: int  # píxeles en la imagen renderizada
    top: int
    width: int
    height: int
    block: int
    paragraph: int
    line: int


@dataclass(frozen=True)
class OcrResult:
    page: PageText  # mismas estructuras que la extracción directa
    words: tuple[OcrWord, ...]
    image_width: int
    image_height: int
    dpi: int
    lang: str


def find_tesseract() -> str | None:
    found = shutil.which("tesseract")
    if found:
        return found
    if _WINDOWS_DEFAULT_EXE.exists():
        return str(_WINDOWS_DEFAULT_EXE)
    return None


def default_tessdata_dir() -> Path | None:
    """TESSDATA_PREFIX si está definido; si no, %LOCALAPPDATA%/processor/tessdata si existe."""
    env = os.environ.get("TESSDATA_PREFIX")
    if env:
        return Path(env)
    local = os.environ.get("LOCALAPPDATA")
    if local and (Path(local) / "processor" / "tessdata").is_dir():
        return Path(local) / "processor" / "tessdata"
    return None


def _configure(lang: str, tessdata_dir: Path | None) -> None:
    exe = find_tesseract()
    if exe is None:
        raise OcrUnavailableError("No se encontró Tesseract. Instálelo para procesar documentos escaneados.")
    pytesseract.pytesseract.tesseract_cmd = exe
    if tessdata_dir is not None:
        # Tesseract lee esta variable; evita problemas de comillas con rutas que tienen espacios.
        os.environ["TESSDATA_PREFIX"] = str(tessdata_dir)
    available = set(pytesseract.get_languages(config=""))
    missing = [code for code in lang.split("+") if code not in available]
    if missing:
        raise OcrUnavailableError(f"Faltan los datos de idioma de Tesseract: {', '.join(missing)}")


def words_to_page(
    data: dict[str, list], pdf_page: int, image_width: int, image_height: int
) -> tuple[PageText, tuple[OcrWord, ...]]:
    """Convierte la salida de image_to_data (Output.DICT) en PageText + palabras."""
    words: list[OcrWord] = []
    for i, text in enumerate(data["text"]):
        if data["level"][i] != 5 or not str(text).strip():
            continue
        words.append(
            OcrWord(
                text=str(text).strip(),
                conf=float(data["conf"][i]),
                left=int(data["left"][i]),
                top=int(data["top"][i]),
                width=int(data["width"][i]),
                height=int(data["height"][i]),
                block=int(data["block_num"][i]),
                paragraph=int(data["par_num"][i]),
                line=int(data["line_num"][i]),
            )
        )

    grouped: dict[tuple[int, int, int], list[OcrWord]] = {}
    for w in words:  # se conserva el orden de lectura de Tesseract
        grouped.setdefault((w.block, w.paragraph, w.line), []).append(w)

    lines = tuple(
        Line(
            text=" ".join(w.text for w in ws),
            top=min(w.top for w in ws) / image_height,
            bottom=max(w.top + w.height for w in ws) / image_height,
            left=min(w.left for w in ws) / image_width,
            right=max(w.left + w.width for w in ws) / image_width,
        )
        for ws in grouped.values()
    )
    text = "\n".join(line.text for line in lines)
    page = PageText(
        pdf_page=pdf_page,
        text=text,
        lines=lines,
        char_count=len(text),
        width=float(image_width),
        height=float(image_height),
    )
    return page, tuple(words)


FULL_PAGE_IMAGE = 0.90  # parte de la página que debe cubrir la imagen para tratarla como un escaneo


def render_dpi(page: pdfium.PdfPage, dpi: int) -> int:
    """Resolución a la que se renderiza la página para el OCR.

    Si la página es una sola imagen que la cubre (un escaneo) y la imagen tiene menos resolución que
    `dpi`, se usa la de la imagen: aumentarla empeoraba el OCR de un escaneo con ruido (medido el 27
    dic. 2026: 200 ppp, 3 de 4 líneas de control a 200 ppp y 0 de 4 a 300). Nunca se sube por encima
    de `dpi`: a 600 ppp el OCR era 1,6 veces más lento sin ganar nada. No medido por debajo de 200 ppp.
    """
    images = [obj for obj in page.get_objects() if obj.type == pdfium_c.FPDF_PAGEOBJ_IMAGE]
    if len(images) != 1:
        return dpi
    width_pt, height_pt = page.get_size()
    left, bottom, right, top = images[0].get_bounds()
    if (right - left) * (top - bottom) < FULL_PAGE_IMAGE * width_pt * height_pt:
        return dpi
    px_w, px_h = images[0].get_px_size()
    native = min(px_w / ((right - left) / 72), px_h / ((top - bottom) / 72))
    return min(dpi, round(native))


def ocr_pdf_page(
    path: str | Path,
    pdf_page: int,
    lang: str = DEFAULT_LANG,
    dpi: int = DEFAULT_DPI,
    tessdata_dir: Path | None = None,
) -> OcrResult:
    """OCR de una página (1-based) del PDF."""
    _configure(lang, tessdata_dir if tessdata_dir is not None else default_tessdata_dir())
    pdf = pdfium.PdfDocument(str(path))
    try:
        page = pdf[pdf_page - 1]
        try:
            width_pt, height_pt = page.get_size()
            dpi = render_dpi(page, dpi)
            image = page.render(scale=dpi / 72).to_pil()
        finally:
            page.close()
    finally:
        pdf.close()

    data = pytesseract.image_to_data(image, lang=lang, output_type=pytesseract.Output.DICT)
    ocr_page, words = words_to_page(data, pdf_page, image.width, image.height)
    # El tamaño de la página se informa en puntos PDF, igual que en la extracción directa.
    ocr_page = PageText(
        pdf_page=ocr_page.pdf_page,
        text=ocr_page.text,
        lines=ocr_page.lines,
        char_count=ocr_page.char_count,
        width=width_pt,
        height=height_pt,
    )
    return OcrResult(
        page=ocr_page, words=words, image_width=image.width, image_height=image.height, dpi=dpi, lang=lang
    )
