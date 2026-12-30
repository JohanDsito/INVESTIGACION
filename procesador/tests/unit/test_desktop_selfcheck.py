"""«Comprobar instalación» y ``--comprobar`` (CLAUDE.md §20, tarea 5): dice en palabras sencillas si el
programa puede procesar y leer escaneos, y lo deja en el registro local."""

from types import SimpleNamespace

import pytest

from processor import ocr
from processor.desktop.selfcheck import run_check
from processor.desktop.session import SessionError
from processor.samplepdf import sample_words
from processor.send import SendLog


def _info(source="incluido", version="5.5.6", languages=("spa", "eng", "fra", "osd")):
    return lambda lang: ocr.TesseractInfo(source=source, version=version, languages=frozenset(languages))


def _reads(text):
    return lambda path, page, lang: SimpleNamespace(page=SimpleNamespace(text=text))


GOOD_TEXT = " ".join(sample_words())


def _check(tmp_path, **kw):
    log = SendLog(tmp_path / "registro" / "envios.log")
    options = {"info": _info(), "ocr_page": _reads(GOOD_TEXT), "protect": lambda b: b[::-1],
               "unprotect": lambda b: b[::-1]}
    options.update(kw)
    report = run_check(tmp_path, log=log, **options)
    return report, (tmp_path / "registro" / "envios.log").read_text(encoding="utf-8")


def test_everything_ok_in_plain_words_and_in_the_log(tmp_path):
    report, log = _check(tmp_path)
    assert report.ok
    assert report.summary == "Todo está listo: el programa puede procesar documentos y leer escaneos."
    details = [item.detail for item in report.items]
    assert details[0].startswith("Versión del programa: ")
    assert "Lector de escaneos: incluido en el programa (Tesseract 5.5.6)." in details
    assert "Idiomas para leer escaneos: español, inglés y francés." in details
    assert any(d.startswith("Prueba de lectura de un escaneo: leyó ") for d in details)
    assert "| comprobacion | estado=ok tesseract=incluido segundos=" in log
    assert not (tmp_path / "comprobacion").exists()  # el PDF de prueba no se queda


def test_missing_tesseract(tmp_path):
    def missing(lang):
        raise ocr.OcrUnavailableError("No se encontró Tesseract.")

    report, log = _check(tmp_path, info=missing)
    assert not report.ok
    by_key = {item.key: item for item in report.items}
    assert not by_key["lector"].ok and "No se encontró el lector de escaneos" in by_key["lector"].detail
    assert not by_key["lectura"].ok and "no se pudo probar" in by_key["lectura"].detail
    assert report.summary.startswith("Hay un problema con la instalación: No se encontró el lector de escaneos")
    assert "avisa al desarrollador" in report.summary.lower()
    assert "estado=fallo etapa=lector tesseract=ninguno" in log


def test_missing_languages_are_named_in_spanish(tmp_path):
    report, _ = _check(tmp_path, info=_info(languages=("eng", "osd")))
    item = {i.key: i for i in report.items}["idiomas"]
    assert not item.ok and item.detail == "Faltan idiomas para leer escaneos: español y francés."


def test_reading_badly_fails(tmp_path):
    report, log = _check(tmp_path, ocr_page=_reads("xx yy zz"))
    item = {i.key: i for i in report.items}["lectura"]
    assert not item.ok and "no leyó bien" in item.detail
    assert "etapa=lectura" in log


def test_windows_protection_failing(tmp_path):
    def broken(data):
        raise SessionError("no")

    report, _ = _check(tmp_path, protect=broken)
    item = {i.key: i for i in report.items}["sesion"]
    assert not item.ok and "no funciona" in item.detail


def test_unexpected_error_in_a_check_is_reported_not_raised(tmp_path):
    def boom(path, page, lang):
        raise ZeroDivisionError("texto que no debe ir al registro")

    report, log = _check(tmp_path, ocr_page=boom)
    item = {i.key: i for i in report.items}["lectura"]
    assert not item.ok and "ZeroDivisionError" in item.detail
    assert "texto que no debe" not in log and "tipo_error=ZeroDivisionError" in log


@pytest.mark.tesseract
def test_real_reading_with_tesseract(tmp_path):
    if ocr.find_tesseract() is None:
        pytest.skip("Tesseract no está instalado")
    report = run_check(tmp_path, log=SendLog(tmp_path / "envios.log"))
    lectura = {i.key: i for i in report.items}["lectura"]
    assert lectura.ok, lectura.detail


def _hidden_os_error(lang):
    # Así lo hace pytesseract: cualquier OSError al lanzar tesseract.exe se convierte en
    # TesseractNotFoundError, y el error real queda en __context__.
    import pytesseract

    try:
        raise PermissionError(13, "C:\\ruta\\privada\\tesseract.exe", None, 5)
    except OSError:
        raise pytesseract.TesseractNotFoundError()


def test_the_log_keeps_the_real_windows_error_behind_tesseract_not_found(tmp_path):
    # Visto al armar (2 veces, en el primer arranque tras PyInstaller): «TesseractNotFoundError» sin más.
    report, log = _check(tmp_path, info=_hidden_os_error)
    assert not report.ok
    assert "tipo_error=TesseractNotFoundError" in log and "causa=PermissionError_winerror_5" in log
    assert "ruta" not in log and "privada" not in log


def test_tesseract_failing_to_start_is_explained_and_its_exit_code_logged(tmp_path):
    def failing(lang):
        raise ocr.TesseractFailed(3221225794)

    report, log = _check(tmp_path, info=failing)
    assert not report.ok
    reader = next(item for item in report.items if item.key == "lector")
    assert "no arrancó" in reader.detail and "TesseractFailed" not in reader.detail
    assert "etapa=comprobacion_lector" in log and "causa=codigo_salida_3221225794_0xC0000142" in log
