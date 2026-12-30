"""OCR de páginas sin capa de texto: pypdfium2 (página → imagen) + Tesseract (pytesseract).

Sin ocrmypdf ni Ghostscript. Además del texto se guardan las coordenadas de cada palabra
(image_to_data), en píxeles de la imagen renderizada, para poder resaltar más adelante
sobre la imagen de la página.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
import pytesseract
from packaging.version import InvalidVersion, Version  # ya la trae pytesseract (y la usa para lo mismo)
from PIL import Image, ImageDraw, ImageFilter

from processor.extract import Line, PageText

DEFAULT_LANG = "spa+eng+fra"
DEFAULT_DPI = 300
_WINDOWS_DEFAULT_EXE = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")


class OcrUnavailableError(RuntimeError):
    """Tesseract o sus datos de idioma no están disponibles."""


class TesseractFailed(OcrUnavailableError):
    """Tesseract no arrancó o terminó con un código de error al pedirle su versión o sus idiomas.

    Guarda el código de salida (``returncode``; ``None`` si ni siquiera se pudo abrir, y entonces el error de
    Windows queda encadenado) para el registro local. El mensaje no lleva rutas.
    """

    def __init__(self, returncode: int | None) -> None:
        self.returncode = returncode
        what = "no se pudo abrir" if returncode is None else f"no arrancó bien (código de salida {returncode})"
        super().__init__(f"El lector de escaneos (Tesseract) {what}. Vuelve a intentarlo; si se repite, avisa "
                         "al desarrollador.")  # fmt: skip


# Sin ventana de consola: el programa del PC no tiene consola, y Windows abriría una para tesseract.exe.
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_LANG_LINE = re.compile(r"^[a-z_]+$")
_languages_cache: dict[tuple[str, str | None], frozenset[str]] = {}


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
    unread_lines: tuple[tuple[float, float], ...] = ()  # tinta sin palabras leídas (ver unread_ink_lines)
    mean_conf: float | None = None  # confianza media de las palabras (informativa: no delata líneas perdidas)


@dataclass(frozen=True)
class TesseractInfo:
    source: str  # "incluido" (la del programa instalado) o "sistema" (la del PC)
    version: str
    languages: frozenset[str]


def bundled_tesseract_dir() -> Path | None:
    """Carpeta ``tesseract`` junto al programa instalado (PyInstaller); ``None`` si se usa desde el código.

    El programa instalado usa solo esta: nunca la Tesseract del PATH ni ``TESSDATA_PREFIX`` del PC,
    que podrían ser de otra versión o no tener los idiomas.
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / "tesseract"
    return None


def find_tesseract() -> str | None:
    bundled = bundled_tesseract_dir()
    if bundled is not None:
        exe = bundled / "tesseract.exe"
        return str(exe) if exe.is_file() else None
    found = shutil.which("tesseract")
    if found:
        return found
    if _WINDOWS_DEFAULT_EXE.exists():
        return str(_WINDOWS_DEFAULT_EXE)
    return None


def tesseract_source() -> str:
    """«incluido», «sistema» o «ninguno» (para el registro local, sin rutas)."""
    if find_tesseract() is None:
        return "ninguno"
    return "incluido" if bundled_tesseract_dir() is not None else "sistema"


def check_ocr_available(lang: str = DEFAULT_LANG, tessdata_dir: Path | None = None) -> None:
    """Comprueba Tesseract y sus idiomas antes de empezar; si falta algo, OcrUnavailableError."""
    _configure(lang, tessdata_dir if tessdata_dir is not None else default_tessdata_dir())


_WORD = re.compile(r"\w+")


def _words(text: str) -> list[str]:
    plain = "".join(c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c))
    return _WORD.findall(plain)


def layer_similarity(layer_text: str, ocr_text: str) -> float:
    """Parecido (0–100, un decimal) entre la capa de texto original y el OCR de la misma página.

    Se compara palabra por palabra, sin mayúsculas, tildes, signos ni saltos de línea: lo que cuenta
    son las palabras distintas, pegadas o perdidas. Informativo: no dice cuál de los dos acierta.
    """
    a, b = _words(layer_text), _words(ocr_text)
    if not a and not b:
        return 100.0
    return round(SequenceMatcher(None, a, b, autojunk=False).ratio() * 100, 1)


def default_tessdata_dir() -> Path | None:
    """Los idiomas del programa instalado; si no, TESSDATA_PREFIX o %LOCALAPPDATA%/processor/tessdata."""
    bundled = bundled_tesseract_dir()
    if bundled is not None:
        return bundled / "tessdata"
    env = os.environ.get("TESSDATA_PREFIX")
    if env:
        return Path(env)
    local = os.environ.get("LOCALAPPDATA")
    if local and (Path(local) / "processor" / "tessdata").is_dir():
        return Path(local) / "processor" / "tessdata"
    return None


def _point_to_tesseract(tessdata_dir: Path | None) -> None:
    exe = find_tesseract()
    if exe is None:
        raise OcrUnavailableError("No se encontró Tesseract. Instálelo para procesar documentos escaneados.")
    pytesseract.pytesseract.tesseract_cmd = exe
    if tessdata_dir is not None:
        # Tesseract lee esta variable; evita problemas de comillas con rutas que tienen espacios.
        os.environ["TESSDATA_PREFIX"] = str(tessdata_dir)


def _run_tesseract(argument: str, ok_codes: tuple[int, ...] = (0,)) -> str:
    """Lanza tesseract.exe con un argumento (``--version``, ``--list-langs``) sin ventana de consola.

    No se usan ``get_tesseract_version`` ni ``get_languages`` de pytesseract: no ocultan la ventana (visto en
    Windows Sandbox: una ventana negra de tesseract.exe al empezar el primer envío) y, si Tesseract termina
    con un código raro, dan «TesseractNotFoundError» sin decir cuál.
    """
    try:
        done = subprocess.run([pytesseract.pytesseract.tesseract_cmd, argument], stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=CREATE_NO_WINDOW,
                              timeout=120)  # fmt: skip
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise TesseractFailed(None) from exc
    if done.returncode not in ok_codes:
        raise TesseractFailed(done.returncode)
    return (done.stdout or b"").decode("utf-8", errors="replace")


def tesseract_version() -> str:
    """La versión de la Tesseract configurada («5.5.6»). Se la pasa también a pytesseract (ver abajo)."""
    first = _run_tesseract("--version").splitlines()
    parts = first[0].split() if first else []
    version = parts[1].lstrip("v") if len(parts) > 1 else "desconocida"
    _hand_version_to_pytesseract(version)
    return version


def _hand_version_to_pytesseract(version: str) -> None:
    """``pytesseract.image_to_data`` comprueba la versión de Tesseract una vez por proceso, lanzando
    ``tesseract --version`` sin ocultar la ventana: en el programa sin consola salía una ventana negra en la
    primera página (visto en Windows Sandbox). Se le deja guardada la nuestra, leída sin ventana; si no se
    entiende, se deja como estaba y la pide pytesseract (como antes). Usa la caché de ``run_once`` de
    pytesseract 0.3.13; una prueba avisa si cambia."""
    try:
        parsed = Version(version)
    except InvalidVersion:
        return
    pytesseract.pytesseract.get_tesseract_version._result = parsed


def _pytesseract_has_version() -> bool:
    cached = pytesseract.pytesseract.get_tesseract_version
    return getattr(cached, "_result", cached) is not cached


def tesseract_languages() -> frozenset[str]:
    """Los idiomas de la Tesseract configurada. Se pregunta una vez por programa y carpeta de idiomas (no en
    cada página); un fallo no se recuerda."""
    key = (pytesseract.pytesseract.tesseract_cmd, os.environ.get("TESSDATA_PREFIX"))
    if key not in _languages_cache:
        lines = _run_tesseract("--list-langs", ok_codes=(0, 1)).splitlines()[1:]  # 1: Tesseract 3.x
        _languages_cache[key] = frozenset(line.strip() for line in lines if _LANG_LINE.match(line.strip()))
    return _languages_cache[key]


def clear_language_cache() -> None:
    _languages_cache.clear()


def tesseract_info(lang: str = DEFAULT_LANG) -> TesseractInfo:
    """Qué Tesseract se usa, su versión y los idiomas que tiene (para «Comprobar instalación»)."""
    _point_to_tesseract(default_tessdata_dir())
    return TesseractInfo(source=tesseract_source(), version=tesseract_version(), languages=tesseract_languages())


def _configure(lang: str, tessdata_dir: Path | None) -> None:
    _point_to_tesseract(tessdata_dir)
    if not _pytesseract_has_version():
        tesseract_version()  # antes de image_to_data, para que pytesseract no la pida con ventana
    available = set(tesseract_languages())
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


# Líneas con tinta sin leer (señal aprobada el 27 dic. 2026). Medido en 62 páginas: marcó las 4 que
# habían perdido líneas (2 de un escaneo con ruido y PDF 96 y 102 de la Biblioteca hispano americana)
# y ninguna más. No medido cuántas pérdidas se le escapan.
UNREAD_MIN_WIDTH = 0.15  # parte del ancho de la página con tinta para contar como línea
INK_THRESHOLD = 128  # gris por debajo del cual un píxel es tinta (tras quitar motas con un filtro)


def unread_ink_lines(image: Image.Image, words: tuple[OcrWord, ...] | list[OcrWord]) -> tuple[tuple[float, float], ...]:
    """Franjas (arriba, abajo; 0 = borde superior) con tinta que no queda bajo ninguna palabra leída.

    Tesseract puede saltarse líneas enteras de un escaneo con ruido sin dar palabras, así que la
    confianza no lo delata. Se tapan las cajas de las palabras y se buscan franjas del alto de media
    letra con tinta en al menos UNREAD_MIN_WIDTH del ancho.
    """
    ink = image.convert("L").filter(ImageFilter.MedianFilter(3)).point(lambda v: 255 if v < INK_THRESHOLD else 0)
    draw = ImageDraw.Draw(ink)
    heights = []
    for w in words:
        heights.append(w.height)
        pad = max(2, w.height // 4)
        draw.rectangle([w.left - pad, w.top - pad, w.left + w.width + pad, w.top + w.height + pad], fill=0)
    width, height = ink.size
    letter = sorted(heights)[len(heights) // 2] if heights else max(8, height // 100)
    band = max(4, letter // 2)
    columns = max(1, width // 4)
    found: list[list[int]] = []
    for y in range(0, height, band):
        strip = ink.crop((0, y, width, min(height, y + band)))
        if strip.getbbox() is None:
            continue
        inked = sum(strip.resize((columns, 1), Image.BOX).histogram()[9:])
        if inked / columns < UNREAD_MIN_WIDTH:
            continue
        if found and y - found[-1][1] <= 2 * band:
            found[-1][1] = y + band
        else:
            found.append([y, y + band])
    return tuple((top / height, min(bottom, height) / height) for top, bottom in found)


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
    mean_conf = round(sum(w.conf for w in words) / len(words), 1) if words else None
    return OcrResult(
        page=ocr_page, words=words, image_width=image.width, image_height=image.height, dpi=dpi, lang=lang,
        unread_lines=unread_ink_lines(image, words), mean_conf=mean_conf,
    )  # fmt: skip
