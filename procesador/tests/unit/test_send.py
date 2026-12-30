"""Procesar y subir desde el PC del cliente (CLAUDE.md §20, tarea 3), sin red.

Cancelar entre páginas, carpeta de trabajo por documento y registro local para soporte. La subida
de extremo a extremo (API real y almacén en memoria) está en ``backend/tests/integration/test_send_e2e_db.py``.
"""

import re
from pathlib import Path

import pytest
from textpdf import text_pdf

from processor import __version__
from processor.pipeline import ProcessCancelled, process_pdf
from processor.send import (
    LOG_FIELDS,
    SendError,
    SendLog,
    default_base_dir,
    spanish_count,
    spanish_number,
    send,
    work_dir_for,
)

SHA = "ab" * 32


@pytest.fixture
def pdf(tmp_path) -> Path:
    path = tmp_path / "Informe de prueba.pdf"
    path.write_bytes(text_pdf(4))
    return path


def test_version_is_0_7_0():
    assert __version__ == "0.7.1"


# --- Cancelar entre páginas -----------------------------------------------------------------------


def test_numbers_use_the_spanish_thousands_separator():
    assert [spanish_number(n) for n in (7, 604, 1968, 1051, 66969, 1234567)] == [
        "7", "604", "1.968", "1.051", "66.969", "1.234.567"]


def test_counts_agree_in_number():
    # Visto en el Sandbox: «Subido: DOC-906 · 2 páginas · 1 fragmentos.»
    assert spanish_count(1, "fragmento", "fragmentos") == "1 fragmento"
    assert spanish_count(0, "página", "páginas") == "0 páginas"
    assert spanish_count(1968, "fragmento", "fragmentos") == "1.968 fragmentos"


def test_cancel_stops_between_pages_and_the_next_run_resumes(pdf, tmp_path):
    seen = []

    def stop_after_two():
        return len(seen) >= 2

    with pytest.raises(ProcessCancelled):
        process_pdf(pdf, tmp_path / "out", on_progress=seen.append, should_stop=stop_after_two)
    assert [e.pdf_page for e in seen] == [1, 2]
    assert not (tmp_path / "out" / "Informe de prueba.json").exists()

    events = []
    result = process_pdf(pdf, tmp_path / "out", on_progress=events.append)
    assert (result.pages_reused, result.pages_processed) == (2, 2)
    assert [e.reused for e in events] == [True, True, False, False]


def test_cancel_before_the_first_page(pdf, tmp_path):
    with pytest.raises(ProcessCancelled):
        process_pdf(pdf, tmp_path / "out", should_stop=lambda: True)


# --- Carpetas -------------------------------------------------------------------------------------


def test_default_base_dir_is_in_local_app_data(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert default_base_dir() == tmp_path / "processor"


def test_work_dir_is_one_folder_per_document_inside_envios(tmp_path):
    assert work_dir_for(tmp_path, SHA) == tmp_path / "envios" / SHA[:16]
    with pytest.raises(ValueError):
        work_dir_for(tmp_path, "../../fuera")


# --- Registro local -------------------------------------------------------------------------------


def test_log_line_has_time_version_event_and_fields(tmp_path):
    log = SendLog(tmp_path / "registro" / "envios.log")
    log.write("inicio", archivo="Informe «final».pdf", huella=SHA[:12])
    log.write("subido", doc_id="DOC-064", estado="loaded", paginas=4, segundos=1.5)
    lines = (tmp_path / "registro" / "envios.log").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    assert re.match(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:\d\d \| " + re.escape(__version__) + r" \| inicio \| ", lines[0])
    assert 'archivo="Informe «final».pdf"' in lines[0] and f"huella={SHA[:12]}" in lines[0]
    assert lines[1].endswith('| subido | doc_id=DOC-064 estado=loaded paginas=4 segundos=1.5')


def test_log_only_accepts_known_fields(tmp_path):
    """Una lista cerrada: el registro nunca recibe la ficha, texto de los documentos ni secretos."""
    log = SendLog(tmp_path / "envios.log")
    for forbidden in ("titulo", "token", "texto", "contrasena", "url", "metadata"):
        assert forbidden not in LOG_FIELDS
        with pytest.raises(ValueError):
            log.write("inicio", **{forbidden: "x"})
    assert not (tmp_path / "envios.log").exists()


def test_log_values_stay_on_one_line(tmp_path):
    log = SendLog(tmp_path / "envios.log")
    log.write("error", error="primera línea\nsegunda línea")
    assert len((tmp_path / "envios.log").read_text(encoding="utf-8").splitlines()) == 1


def test_log_is_trimmed_keeping_the_most_recent_lines(tmp_path):
    path = tmp_path / "envios.log"
    log = SendLog(path, max_bytes=2_000)
    for i in range(200):
        log.write("inicio", archivo=f"documento {i:03d}.pdf")
    text = path.read_text(encoding="utf-8")
    assert len(text.encode("utf-8")) <= 2_000
    assert "documento 199.pdf" in text and "documento 000.pdf" not in text
    assert all(re.match(r"^\d{4}-", line) for line in text.splitlines())  # sin líneas cortadas


# --- Comprobaciones antes de conectar ---------------------------------------------------------------


def test_missing_pdf_and_bad_api_url_fail_before_connecting(pdf, tmp_path):
    with pytest.raises(SendError, match="No existe el archivo"):
        send(tmp_path / "no.pdf", api_url="https://api.example.org", token="t", base_dir=tmp_path)
    with pytest.raises(SendError, match="https://"):
        send(pdf, api_url="http://api.example.org", token="t", base_dir=tmp_path)


def test_bad_metadata_fails_before_connecting(pdf, tmp_path):
    with pytest.raises(SendError, match="campo"):
        send(pdf, api_url="https://api.example.org", token="t", base_dir=tmp_path, metadata={"isbn": "x"})
    with pytest.raises(SendError, match="título"):
        send(pdf, api_url="https://api.example.org", token="t", base_dir=tmp_path, metadata={"title": "x" * 1001})


def test_unreachable_api_is_logged_without_secrets(pdf, tmp_path):
    token = "token-secreto-de-prueba-0123456789"
    with pytest.raises(SendError, match="No se pudo conectar"):
        send(pdf, api_url="http://127.0.0.1:9", token=token, base_dir=tmp_path,
             metadata={"title": "Título que no va al registro"})  # fmt: skip
    log = (tmp_path / "registro" / "envios.log").read_text(encoding="utf-8")
    assert "| inicio |" in log and "| error |" in log
    assert token not in log and "Título que no va" not in log


def test_error_cause_names_the_os_error_without_its_message_or_path():
    from processor.send import error_cause

    try:
        try:
            raise FileNotFoundError(2, "C:\\Users\\alguien\\x.exe", None, 2)
        except OSError:
            raise RuntimeError("envoltorio")
    except RuntimeError as exc:
        wrapped = exc
    assert error_cause(wrapped) == "FileNotFoundError_winerror_2"
    assert error_cause(PermissionError(13, "x")) == "PermissionError_errno_13"
    assert error_cause(ValueError("texto del documento")) is None
