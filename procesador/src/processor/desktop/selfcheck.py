"""«Comprobar instalación» (menú Ayuda) y ``--comprobar`` (CLAUDE.md §20, tarea 5).

Comprueba, sin conectar con el servidor ni subir nada, que el programa puede trabajar en este PC:
su versión, el lector de escaneos (Tesseract) y sus idiomas, una lectura de verdad con OCR de un PDF
inventado (``processor.samplepdf``), que la carpeta de datos se puede escribir y que la protección de
Windows (DPAPI) cifra y descifra. El resultado sale en palabras sencillas y queda en el registro local
(sin rutas ni texto: solo el estado, la etapa que falló y de dónde salió Tesseract).
"""

from __future__ import annotations

import re
import shutil
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from processor import __version__, ocr
from processor.desktop import session
from processor.samplepdf import sample_pdf, sample_words
from processor.send import SendLog, error_cause

CHECK_DIR = "comprobacion"
MIN_READ_RATIO = 0.8  # palabras del PDF inventado que el OCR debe leer
LANG_NAMES = {"spa": "español", "eng": "inglés", "fra": "francés"}


@dataclass(frozen=True)
class CheckItem:
    key: str
    ok: bool
    detail: str


@dataclass(frozen=True)
class CheckReport:
    ok: bool
    summary: str
    items: tuple[CheckItem, ...]
    seconds: float


def spanish_list(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " y " + names[-1]


def report_text(report: CheckReport) -> str:
    """El resultado para mostrar en la ventana."""
    lines = [("Bien: " if item.ok else "Problema: ") + item.detail for item in report.items]
    return report.summary + ("\n\n" + "\n".join(lines) if lines else "")


def failed_report(error: BaseException) -> CheckReport:
    return CheckReport(ok=False, items=(), seconds=0.0,
                       summary=f"No se pudo terminar la comprobación: error inesperado del programa "
                               f"({type(error).__name__}). Avisa al desarrollador; el detalle quedó en el "
                               "registro del programa.")  # fmt: skip


def _words(text: str) -> list[str]:
    return [w for w in (re.sub(r"[^\w]", "", t).lower() for t in text.split()) if w]


def run_check(
    base_dir: Path,
    *,
    log: SendLog | None = None,
    app_version: str = __version__,
    lang: str = ocr.DEFAULT_LANG,
    info: Callable[[str], ocr.TesseractInfo] = ocr.tesseract_info,
    ocr_page: Callable = ocr.ocr_pdf_page,
    protect: Callable[[bytes], bytes] = session.protect,
    unprotect: Callable[[bytes], bytes] = session.unprotect,
) -> CheckReport:
    base_dir = Path(base_dir)
    started = time.monotonic()
    items: list[CheckItem] = [CheckItem("programa", True, f"Versión del programa: {app_version}.")]
    errors: list[tuple[str, str]] = []

    def guarded(key: str, label: str, fn: Callable[[], CheckItem]) -> CheckItem:
        try:
            return fn()
        except Exception as exc:  # un fallo del programa se informa; no tumba la comprobación
            errors.append((key, type(exc).__name__, error_cause(exc)))
            return CheckItem(key, False, f"{label}: error inesperado del programa ({type(exc).__name__}).")

    # Lector de escaneos y sus idiomas
    tesseract: ocr.TesseractInfo | None = None

    def reader() -> CheckItem:
        nonlocal tesseract
        try:
            tesseract = info(lang)
        except ocr.TesseractFailed as exc:  # antes que OcrUnavailableError, que la incluye
            errors.append(("lector", type(exc).__name__, error_cause(exc)))
            return CheckItem("lector", False, "El lector de escaneos (Tesseract) no arrancó. Vuelve a probar; si "
                             "se repite, avisa al desarrollador.")  # fmt: skip
        except ocr.OcrUnavailableError:
            return CheckItem("lector", False, "No se encontró el lector de escaneos (Tesseract).")
        where = "incluido en el programa" if tesseract.source == "incluido" else "el instalado en este PC"
        return CheckItem("lector", True, f"Lector de escaneos: {where} (Tesseract {tesseract.version}).")

    items.append(guarded("lector", "Lector de escaneos", reader))
    wanted = [code for code in lang.split("+") if code]
    if tesseract is None:
        items.append(CheckItem("idiomas", False, "Idiomas para leer escaneos: no se pudo probar porque falta el "
                                                 "lector de escaneos."))  # fmt: skip
    else:
        missing = [LANG_NAMES.get(c, c) for c in wanted if c not in tesseract.languages]
        names = spanish_list([LANG_NAMES.get(c, c) for c in wanted])
        items.append(CheckItem("idiomas", not missing,
                               f"Faltan idiomas para leer escaneos: {spanish_list(missing)}." if missing
                               else f"Idiomas para leer escaneos: {names}."))  # fmt: skip

    # Lectura de verdad con OCR
    def reading() -> CheckItem:
        label = "Prueba de lectura de un escaneo"
        if tesseract is None:
            return CheckItem("lectura", False, f"{label}: no se pudo probar porque falta el lector de escaneos.")
        if not items[-1].ok:
            return CheckItem("lectura", False, f"{label}: no se pudo probar porque faltan idiomas.")
        folder = base_dir / CHECK_DIR
        try:
            folder.mkdir(parents=True, exist_ok=True)
            pdf = folder / "prueba.pdf"
            pdf.write_bytes(sample_pdf(1))
            text = ocr_page(pdf, 1, lang).page.text
        finally:
            shutil.rmtree(folder, ignore_errors=True)
        expected, read = Counter(sample_words(1)), Counter(_words(text))
        total = sum(expected.values())
        found = sum(min(n, read[w]) for w, n in expected.items())
        if found >= MIN_READ_RATIO * total:
            return CheckItem("lectura", True, f"{label}: leyó {found} de {total} palabras.")
        return CheckItem("lectura", False, f"{label}: no leyó bien (solo {found} de {total} palabras).")

    items.append(guarded("lectura", "Prueba de lectura de un escaneo", reading))

    def data_dir() -> CheckItem:
        label = "Carpeta de datos del programa"
        try:
            base_dir.mkdir(parents=True, exist_ok=True)
            probe = base_dir / ".comprobacion"
            probe.write_bytes(b"ok")
            probe.unlink()
        except OSError:
            return CheckItem("datos", False, f"{label}: no se puede escribir.")
        return CheckItem("datos", True, f"{label}: se puede escribir.")

    items.append(guarded("datos", "Carpeta de datos del programa", data_dir))

    def protection() -> CheckItem:
        label = "Protección del acceso guardado (Windows)"
        sample = b"comprobacion de la proteccion"
        try:
            works = unprotect(protect(sample)) == sample
        except session.SessionError:
            works = False
        if works:
            return CheckItem("sesion", True, f"{label}: funciona.")
        return CheckItem("sesion", False, f"{label}: no funciona; el programa no podrá recordar tu sesión.")

    items.append(guarded("sesion", "Protección del acceso guardado (Windows)", protection))

    failed = [item for item in items if not item.ok]
    seconds = time.monotonic() - started
    if failed:
        summary = (f"Hay un problema con la instalación: {failed[0].detail} Avisa al desarrollador; el detalle "
                   "quedó en el registro del programa.")  # fmt: skip
    else:
        summary = "Todo está listo: el programa puede procesar documentos y leer escaneos."
    if log is not None:
        for key, name, cause in errors:
            log.write("error_programa", etapa=f"comprobacion_{key}", tipo_error=name, causa=cause)
        log.write("comprobacion", estado="fallo" if failed else "ok", etapa=failed[0].key if failed else None,
                  tesseract=tesseract.source if tesseract else "ninguno", segundos=seconds)  # fmt: skip
    return CheckReport(ok=not failed, summary=summary, items=tuple(items), seconds=seconds)
