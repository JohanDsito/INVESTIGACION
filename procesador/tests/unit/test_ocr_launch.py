"""Tesseract se lanza sin ventana de consola para leer su versión y sus idiomas (CLAUDE.md §20, tarea 6).

Visto en Windows Sandbox: pytesseract lanza ``--version`` y ``--list-langs`` sin ocultar la ventana, y el
programa (sin consola) mostraba una ventana negra de ``tesseract.exe`` al empezar el primer envío y en
«Comprobar instalación». Además, si Tesseract terminaba con un código raro, pytesseract daba
«TesseractNotFoundError» sin decir cuál: ahora el código queda en el error y en el registro local.
"""

import subprocess
from types import SimpleNamespace

import pytest

from processor import ocr
from processor.send import error_cause

LANGS_OUT = b"List of available languages in \"C:\\x\\tessdata/\" (4):\r\neng\r\nfra\r\nosd\r\nspa\r\n"


@pytest.fixture
def runs(monkeypatch):
    calls = []
    answers = {}

    def fake_run(cmd, **kw):
        calls.append((cmd, kw))
        answer = answers.get(cmd[-1], (0, b""))
        if isinstance(answer, BaseException):
            raise answer
        code, out = answer
        return SimpleNamespace(returncode=code, stdout=out)

    monkeypatch.setattr(ocr.subprocess, "run", fake_run)
    monkeypatch.setattr(ocr.pytesseract.pytesseract, "tesseract_cmd", "C:\\prog\\tesseract.exe")
    ocr.clear_language_cache()
    yield SimpleNamespace(calls=calls, answers=answers)
    ocr.clear_language_cache()


def test_tesseract_is_launched_without_a_console_window(runs):
    runs.answers["--list-langs"] = (0, LANGS_OUT)
    ocr.tesseract_languages()
    cmd, kw = runs.calls[0]
    assert cmd == ["C:\\prog\\tesseract.exe", "--list-langs"]
    assert kw["creationflags"] & getattr(subprocess, "CREATE_NO_WINDOW", 0) == getattr(subprocess, "CREATE_NO_WINDOW", 0)
    assert kw["stdin"] is subprocess.DEVNULL and "shell" not in kw


def test_languages_and_version_are_read_from_the_output(runs):
    runs.answers["--list-langs"] = (0, LANGS_OUT)
    runs.answers["--version"] = (0, b"tesseract v5.5.6\r\n leptonica-1.87.0\r\n")
    assert ocr.tesseract_languages() == frozenset({"eng", "fra", "osd", "spa"})
    assert ocr.tesseract_version() == "5.5.6"
    runs.answers["--version"] = (0, b"tesseract 5.4.0.20240606\n")
    assert ocr.tesseract_version() == "5.4.0.20240606"


def test_languages_are_asked_once_per_tesseract_not_once_per_page(runs, monkeypatch):
    runs.answers["--list-langs"] = (0, LANGS_OUT)
    for _ in range(3):
        ocr.tesseract_languages()
    assert len(runs.calls) == 1
    monkeypatch.setenv("TESSDATA_PREFIX", "C:\\otros\\idiomas")  # otros datos de idioma: se vuelve a preguntar
    ocr.tesseract_languages()
    assert len(runs.calls) == 2


def test_a_failure_is_not_remembered(runs):
    runs.answers["--list-langs"] = (3221225794, b"")
    with pytest.raises(ocr.TesseractFailed):
        ocr.tesseract_languages()
    runs.answers["--list-langs"] = (0, LANGS_OUT)
    assert "spa" in ocr.tesseract_languages()


def test_a_strange_exit_code_is_kept_in_the_error_and_for_the_log(runs):
    runs.answers["--list-langs"] = (3221225794, b"")  # 0xC0000142: el programa de consola no pudo iniciarse
    with pytest.raises(ocr.TesseractFailed) as info:
        ocr.tesseract_languages()
    assert info.value.returncode == 3221225794
    assert isinstance(info.value, ocr.OcrUnavailableError)  # quien ya maneja «sin Tesseract» lo maneja igual
    assert "3221225794" in str(info.value) and "C:\\prog" not in str(info.value)
    assert error_cause(info.value) == "codigo_salida_3221225794_0xC0000142"


def test_a_launch_error_keeps_the_windows_error_for_the_log(runs):
    runs.answers["--version"] = PermissionError(13, "C:\\prog\\tesseract.exe", None, 5)
    with pytest.raises(ocr.TesseractFailed) as info:
        ocr.tesseract_version()
    assert info.value.returncode is None and "C:\\prog" not in str(info.value)
    assert error_cause(info.value) == "PermissionError_winerror_5"


def test_pytesseract_is_no_longer_used_for_version_and_languages():
    from pathlib import Path

    source = Path(ocr.__file__).read_text(encoding="utf-8")
    assert "get_languages(" not in source and "get_tesseract_version(" not in source


# --- La versión que pide pytesseract por dentro ------------------------------------------------------
# Visto en Windows Sandbox (con el arreglo anterior ya puesto): seguía saliendo la ventana negra de
# «tesseract.exe --version» en la primera página de cada programa abierto. La lanza ``image_to_data`` de
# pytesseract, que comprueba la versión una vez por proceso sin ocultar la ventana. Se le da la nuestra.


@pytest.fixture
def pyt_version(monkeypatch):
    fn = ocr.pytesseract.pytesseract.get_tesseract_version
    monkeypatch.setattr(fn, "_result", fn)  # vacía, como al abrir el programa

    def launched_by_pytesseract(*args, **kwargs):
        raise AssertionError("pytesseract lanzó tesseract --version (con ventana)")

    monkeypatch.setattr(ocr.pytesseract.pytesseract.subprocess, "check_output", launched_by_pytesseract)
    monkeypatch.setattr(ocr, "find_tesseract", lambda: "C:\\prog\\tesseract.exe")
    return fn


def _versions(runs):
    return [cmd[-1] for cmd, _ in runs.calls].count("--version")


def test_pytesseract_gets_our_version_so_it_does_not_launch_its_own(runs, pyt_version):
    runs.answers["--list-langs"] = (0, LANGS_OUT)
    runs.answers["--version"] = (0, b"tesseract v5.5.6\r\n leptonica-1.87.0\r\n")
    ocr._configure("spa+eng", None)
    assert str(pyt_version(cached=True)) == "5.5.6"  # lo que comprueba image_to_data, sin lanzar nada
    ocr._configure("spa", None)  # las páginas siguientes no vuelven a preguntar
    assert _versions(runs) == 1


def test_the_installation_check_also_hands_its_version_over(runs, pyt_version):
    runs.answers["--list-langs"] = (0, LANGS_OUT)
    runs.answers["--version"] = (0, b"tesseract v5.5.6\r\n")
    assert ocr.tesseract_info().version == "5.5.6"
    ocr._configure("spa", None)  # «Comprobar instalación» lee después una página de prueba
    assert str(pyt_version(cached=True)) == "5.5.6" and _versions(runs) == 1


def test_an_unreadable_version_is_left_to_pytesseract(runs, pyt_version):
    runs.answers["--list-langs"] = (0, LANGS_OUT)
    runs.answers["--version"] = (0, b"algo raro\r\n")
    ocr._configure("spa", None)  # no falla: pytesseract la pedirá él (con ventana, como antes)
    assert pyt_version._result is pyt_version


def test_a_version_that_fails_to_start_keeps_its_exit_code(runs, pyt_version):
    runs.answers["--list-langs"] = (0, LANGS_OUT)
    runs.answers["--version"] = (3221225794, b"")
    with pytest.raises(ocr.TesseractFailed) as info:
        ocr._configure("spa", None)
    assert error_cause(info.value) == "codigo_salida_3221225794_0xC0000142"


def test_pytesseract_still_reads_the_version_from_its_cache():
    # Si una versión nueva de pytesseract cambia esto, la ventana volvería: que lo diga esta prueba.
    import inspect

    assert "get_tesseract_version(cached=True)" in inspect.getsource(ocr.pytesseract.pytesseract.image_to_data)
    assert hasattr(ocr.pytesseract.pytesseract.get_tesseract_version, "_result")
