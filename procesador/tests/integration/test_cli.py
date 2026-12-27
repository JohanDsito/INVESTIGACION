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


def test_cli_warns_about_long_runs_of_pages_without_number(monkeypatch, tmp_path, capsys):
    """Varios tomos en un PDF (caso Biblioteca hispano americana): aviso al final de procesar."""
    from processor import cli
    from processor.pipeline import ProcessResult

    summary = {"high": 10, "inferred": 0, "manual": 0, "none": 524, "needs_review": 524}
    result = ProcessResult(tmp_path / "libro.json", 534, 534, 0, 0, summary, 900,
                           long_null_runs=((1, 30), (41, 534)))  # fmt: skip
    monkeypatch.setattr(cli, "process_pdf", lambda *a, **k: result)
    assert cli.main(["procesar", str(tmp_path / "libro.pdf"), "--salida", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "Páginas sin número impreso seguidas: PDF 1–30 (30 páginas), PDF 41–534 (494 páginas)." in out
    assert "--ajuste" in out and "varios tomos" in out


def test_cli_does_not_warn_without_long_runs(monkeypatch, tmp_path, capsys):
    from processor import cli
    from processor.pipeline import ProcessResult

    summary = {"high": 10, "inferred": 0, "manual": 0, "none": 0, "needs_review": 0}
    monkeypatch.setattr(cli, "process_pdf", lambda *a, **k: ProcessResult(tmp_path / "x.json", 10, 10, 0, 0, summary, 30))
    assert cli.main(["procesar", str(tmp_path / "x.pdf"), "--salida", str(tmp_path)]) == 0
    assert "sin número impreso seguidas" not in capsys.readouterr().out


def test_cli_lists_pages_with_ocr_to_review(monkeypatch, tmp_path, capsys):
    """Señal de tinta sin palabras (27 dic. 2026): el OCR se saltó líneas en esas páginas."""
    from processor import cli
    from processor.pipeline import ProcessResult

    summary = {"high": 0, "inferred": 0, "manual": 0, "none": 2, "needs_review": 2}
    result = ProcessResult(tmp_path / "x.json", 2, 2, 0, 2, summary, 1, ocr_review_pages=(1, 2))
    monkeypatch.setattr(cli, "process_pdf", lambda *a, **k: result)
    assert cli.main(["procesar", str(tmp_path / "x.pdf"), "--salida", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "Páginas con OCR por verificar (líneas con tinta que el OCR no leyó): 1, 2" in out
    assert "revise la imagen" in out
