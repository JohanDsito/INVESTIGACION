"""Paso 4, tarea 7: una página que falla la comprobación de seguridad no rechaza el documento.

La página se rehace con OCR; si el OCR no está disponible, queda fallida (sin texto) y por verificar.
El resto del documento se procesa igual y el resultado lista las páginas afectadas.
La comprobación no se debilita: se simula su fallo, no se quita.
"""

import json

import pypdfium2 as pdfium
import pytest

from processor import pipeline
from processor.cli import main
from processor.extract import PageExtractionError
from processor.ocr import OcrUnavailableError, find_tesseract
from processor.output import validate_document
from processor.pipeline import process_pdf

pytestmark = [pytest.mark.fixtures_required, pytest.mark.tesseract]

if find_tesseract() is None:
    pytest.skip("Tesseract no está instalado: la recuperación usa OCR", allow_module_level=True)

FAILING_PAGE = 2


@pytest.fixture(scope="module")
def three_pages(respuestas_pdf, tmp_path_factory):
    """PDF 39–41 de Respuestas, con su capa de texto."""
    out = tmp_path_factory.mktemp("tres") / "tres_paginas.pdf"
    src, new = pdfium.PdfDocument(str(respuestas_pdf)), pdfium.PdfDocument.new()
    try:
        new.import_pages(src, [38, 39, 40])
        new.save(str(out))
    finally:
        new.close()
        src.close()
    return out


@pytest.fixture
def failing_check(monkeypatch):
    real = pipeline.extract_page

    def extract(page, n):
        if n == FAILING_PAGE:
            raise PageExtractionError(f"Página {n}: el texto de PDFium no coincide con sus caracteres")
        return real(page, n)

    monkeypatch.setattr(pipeline, "extract_page", extract)


@pytest.fixture
def no_ocr(monkeypatch):
    def unavailable(*args, **kwargs):
        raise OcrUnavailableError("Tesseract no está instalado")

    monkeypatch.setattr(pipeline, "ocr_pdf_page", unavailable)


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_a_failing_page_is_redone_with_ocr(three_pages, failing_check, tmp_path):
    result = process_pdf(three_pages, tmp_path)
    data = load(result.output_path)
    assert validate_document(data) == []
    page = data["pages"][FAILING_PAGE - 1]
    assert page["text_source"] == "ocr"
    assert page["text_layer"]["status"] == "unreadable"
    assert page["extraction_error"].startswith(f"Página {FAILING_PAGE}:")
    assert page["lines"] and page["ocr"]["words"]
    for other in (1, 3):
        assert data["pages"][other - 1]["text_source"] == "pdf_text_layer"
        assert data["pages"][other - 1]["extraction_error"] is None
    assert result.recovered_pages == (FAILING_PAGE,)
    assert result.failed_pages == ()


def test_without_ocr_the_page_is_marked_failed_and_the_rest_goes_on(three_pages, failing_check, no_ocr, tmp_path):
    result = process_pdf(three_pages, tmp_path)
    data = load(result.output_path)
    assert validate_document(data) == []
    page = data["pages"][FAILING_PAGE - 1]
    assert page["text_source"] == "none"
    assert page["text_layer"]["status"] == "unreadable"
    assert page["lines"] == [] and page["ocr"] is None and page["clean"]["text"] == ""
    assert page["extraction_error"].startswith(f"Página {FAILING_PAGE}:")
    assert page["printed"]["page"] is None and page["printed"]["needs_review"] is True  # por verificar
    assert result.failed_pages == (FAILING_PAGE,) and result.recovered_pages == ()
    # El resto, procesado igual: PDF 40 de Respuestas es la tercera página (p. 44).
    assert data["pages"][0]["lines"] and data["pages"][2]["lines"]
    assert data["chunks"]
    assert all(span["pdf_page"] != FAILING_PAGE for c in data["chunks"] for span in c["page_spans"])


def test_a_failed_page_is_retried_on_the_next_run(three_pages, failing_check, no_ocr, tmp_path, monkeypatch):
    process_pdf(three_pages, tmp_path)
    monkeypatch.undo()  # vuelve la extracción real y el OCR
    result = process_pdf(three_pages, tmp_path)
    assert result.failed_pages == ()
    assert result.pages_processed == 1 and result.pages_reused == 2  # solo se rehace la fallida
    assert load(result.output_path)["pages"][FAILING_PAGE - 1]["text_source"] == "pdf_text_layer"


def test_cli_lists_the_affected_pages(three_pages, failing_check, no_ocr, tmp_path, capsys):
    assert main(["procesar", str(three_pages), "--salida", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert f"Páginas fallidas, sin texto y por verificar: {FAILING_PAGE}" in out
    assert "Instala Tesseract" in out or "OCR" in out


def test_cli_lists_pages_redone_with_ocr(three_pages, failing_check, tmp_path, capsys):
    assert main(["procesar", str(three_pages), "--salida", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert f"Páginas con la capa de texto ilegible, rehechas con OCR: {FAILING_PAGE}" in out
