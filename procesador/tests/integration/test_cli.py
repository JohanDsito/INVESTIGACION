"""Tarea 7 (integración): programa de línea de comandos."""

import json
import subprocess
import sys

import pytest

from processor.ocr import find_tesseract


def run_cli(*args, cwd=None):
    return subprocess.run(
        [sys.executable, "-m", "processor", *map(str, args)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=cwd,
    )


@pytest.mark.fixtures_required
@pytest.mark.tesseract
def test_cli_processes_a_pdf(image_only_pdf, tmp_path):
    if find_tesseract() is None:
        pytest.skip("Tesseract no está instalado")
    result = run_cli("procesar", image_only_pdf, "--salida", tmp_path, "--doc-id", "DOC-123")
    assert result.returncode == 0, result.stderr
    assert "Página 3/3" in result.stdout
    assert "Fragmentos:" in result.stdout
    data = json.loads((tmp_path / "solo_imagen.json").read_text(encoding="utf-8"))
    assert data["document"]["doc_id"] == "DOC-123"
    assert [p["text_source"] for p in data["pages"]] == ["ocr", "ocr", "ocr"]


def test_cli_reports_missing_file_in_spanish(tmp_path):
    result = run_cli("procesar", tmp_path / "no_existe.pdf", "--salida", tmp_path)
    assert result.returncode == 1
    assert "No se encontró el archivo" in result.stderr


def test_cli_reports_file_that_is_not_a_pdf(tmp_path):
    fake = tmp_path / "falso.pdf"
    fake.write_text("esto no es un PDF", encoding="utf-8")
    result = run_cli("procesar", fake, "--salida", tmp_path)
    assert result.returncode == 1
    assert "No se pudo abrir el PDF" in result.stderr


def test_cli_rejects_invalid_chunk_config(tmp_path):
    fake = tmp_path / "x.pdf"
    fake.write_bytes(b"%PDF-1.4")
    result = run_cli("procesar", fake, "--salida", tmp_path, "--tamano", "100", "--solapamiento", "200")
    assert result.returncode == 1
    assert "solapamiento" in result.stderr.lower() or "overlap" in result.stderr.lower()
