"""Forzar OCR en páginas elegidas, con un PDF real (Paso 4, tarea 7; decisión del 27 dic. 2026).

Una página forzada se lee y se comprueba igual, pero su texto sale del OCR: guarda el parecido con la
capa original y el largo de esa capa, sin su texto. Cambiar los rangos rehace solo esas páginas.
"""

import json

import pypdfium2 as pdfium
import pytest

from processor import ocr as ocr_module
from processor.cli import main
from processor.output import validate_document
from processor.pipeline import ProcessConfig, process_pdf

pytestmark = [pytest.mark.fixtures_required, pytest.mark.tesseract]

if ocr_module.find_tesseract() is None:
    pytest.skip("Tesseract no está instalado", allow_module_level=True)

FORCED = 2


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


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_a_forced_page_takes_its_text_from_the_ocr(three_pages, tmp_path):
    result = process_pdf(three_pages, tmp_path, config=ProcessConfig(force_ocr=((FORCED, FORCED),)))
    data = load(result.output_path)
    assert validate_document(data) == []
    assert data["config"]["force_ocr"] == [[FORCED, FORCED]]
    page = data["pages"][FORCED - 1]
    assert page["text_source"] == "ocr"
    assert page["text_layer"]["status"] == "text"  # la capa se leyó y se comprobó igual
    ocr = page["ocr"]
    assert ocr["forced"] is True and ocr["words"]
    assert 50 < ocr["layer_similarity"] <= 100  # Respuestas tiene una capa de texto buena
    assert ocr["layer_chars"] > 500
    for other in (1, 3):
        assert data["pages"][other - 1]["text_source"] == "pdf_text_layer"
    assert result.forced_pages == (FORCED,)
    assert result.pages_ocr == 1


def test_the_layer_text_is_not_stored(three_pages, tmp_path):
    """Solo el largo y el parecido: el texto de la capa no entra en el JSON de una página forzada."""
    plain = load(process_pdf(three_pages, tmp_path / "a").output_path)
    forced = load(process_pdf(three_pages, tmp_path / "b", config=ProcessConfig(force_ocr=((FORCED, FORCED),))).output_path)
    layer_lines = [line["text"] for line in plain["pages"][FORCED - 1]["lines"]]
    dumped = json.dumps(forced["pages"][FORCED - 1], ensure_ascii=False)
    long_lines = [t for t in layer_lines if len(t) > 40]
    assert long_lines and not any(t in dumped for t in long_lines)


def test_changing_the_ranges_redoes_only_those_pages(three_pages, tmp_path):
    first = process_pdf(three_pages, tmp_path)
    assert first.pages_processed == 3
    forced = process_pdf(three_pages, tmp_path, config=ProcessConfig(force_ocr=((FORCED, FORCED),)))
    assert (forced.pages_processed, forced.pages_reused) == (1, 2)
    again = process_pdf(three_pages, tmp_path, config=ProcessConfig(force_ocr=((FORCED, FORCED),)))
    assert (again.pages_processed, again.pages_reused) == (0, 3)
    back = process_pdf(three_pages, tmp_path)
    assert (back.pages_processed, back.pages_reused) == (1, 2)
    assert load(back.output_path)["pages"][FORCED - 1]["text_source"] == "pdf_text_layer"


def test_a_range_past_the_end_is_rejected_before_processing(three_pages, tmp_path):
    with pytest.raises(ValueError) as exc:
        process_pdf(three_pages, tmp_path, config=ProcessConfig(force_ocr=((2, 5),)))
    assert "La página 5 no existe: el PDF tiene 3 páginas." in str(exc.value)
    assert not list(tmp_path.glob("*.json"))


def test_cli_forces_ocr_and_reports_the_similarity(three_pages, tmp_path, capsys):
    assert main(["procesar", str(three_pages), "--salida", str(tmp_path), "--forzar-ocr", str(FORCED)]) == 0
    out = capsys.readouterr().out
    assert f"Páginas con OCR forzado: {FORCED} (parecido con la capa original:" in out


@pytest.mark.parametrize(
    ("value", "message"),
    [("5-3", "va hacia atrás"), ("x", "no es una página"), ("2-9", "La página 9 no existe")],
)
def test_cli_rejects_bad_ranges(three_pages, tmp_path, capsys, value, message):
    assert main(["procesar", str(three_pages), "--salida", str(tmp_path), "--forzar-ocr", value]) == 1
    err = capsys.readouterr().err
    assert "--forzar-ocr" in err and message in err


def test_cli_without_tesseract_fails_before_processing(three_pages, tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(ocr_module, "find_tesseract", lambda: None)
    assert main(["procesar", str(three_pages), "--salida", str(tmp_path), "--forzar-ocr", "1"]) == 1
    err = capsys.readouterr().err
    assert "No se encontró Tesseract" in err
    assert not (tmp_path / ".trabajo").exists()  # no se empezó a procesar


# --- página impresa de las páginas forzadas: con la capa original --------------------------------

from processor import pipeline  # noqa: E402
from processor.extract import PageExtractionError  # noqa: E402
from dataclasses import replace  # noqa: E402


def _garbled_header(monkeypatch, replacement):
    """El OCR lee mal la primera línea (como «-47-» → «=p» en Biblioteca)."""
    real = pipeline.ocr_pdf_page

    def ocr(*args, **kwargs):
        result = real(*args, **kwargs)
        page = result.page
        top = min(range(len(page.lines)), key=lambda i: page.lines[i].top)
        lines = list(page.lines)
        lines[top] = replace(lines[top], text=replacement)
        return replace(result, page=replace(page, lines=tuple(lines)))

    monkeypatch.setattr(pipeline, "ocr_pdf_page", ocr)


def printed(data):
    return [(p["printed"]["page"], p["printed"]["confidence"]) for p in data["pages"]]


@pytest.fixture(scope="module")
def eight_pages(respuestas_pdf, tmp_path_factory):
    """PDF 39–46 de Respuestas: bastan para confirmar los números (racha de 3 páginas)."""
    out = tmp_path_factory.mktemp("ocho") / "ocho_paginas.pdf"
    src, new = pdfium.PdfDocument(str(respuestas_pdf)), pdfium.PdfDocument.new()
    try:
        new.import_pages(src, list(range(38, 46)))
        new.save(str(out))
    finally:
        new.close()
        src.close()
    return out


def test_a_forced_page_keeps_the_number_read_in_the_layer(eight_pages, tmp_path, monkeypatch):
    plain = load(process_pdf(eight_pages, tmp_path / "capa").output_path)
    _garbled_header(monkeypatch, "=p")
    forced = load(process_pdf(eight_pages, tmp_path / "ocr", config=ProcessConfig(force_ocr=((1, 8),))).output_path)
    assert all(p["text_source"] == "ocr" for p in forced["pages"])
    assert printed(forced) == printed(plain)
    assert any(conf == "high" for _, conf in printed(plain))
    assert validate_document(forced) == []


def test_the_cache_keeps_only_the_edge_lines_of_the_layer(three_pages, tmp_path):
    process_pdf(three_pages, tmp_path, config=ProcessConfig(force_ocr=((FORCED, FORCED),)))
    [cached] = list(tmp_path.glob(f".trabajo/*/pagina_{FORCED:05d}.json"))
    record = json.loads(cached.read_text(encoding="utf-8"))
    assert 1 <= len(record["layer_edge_lines"]) <= 4


def test_a_forced_page_with_an_unreadable_layer_uses_the_ocr_as_before(three_pages, tmp_path, monkeypatch):
    real = pipeline.extract_page

    def extract(page, n):
        if n == FORCED:
            raise PageExtractionError(f"Página {n}: el texto de PDFium no coincide con sus caracteres")
        return real(page, n)

    monkeypatch.setattr(pipeline, "extract_page", extract)
    result = process_pdf(three_pages, tmp_path, config=ProcessConfig(force_ocr=((FORCED, FORCED),)))
    data = load(result.output_path)
    assert data["pages"][FORCED - 1]["ocr"]["forced"] is True
    assert data["pages"][FORCED - 1]["ocr"]["layer_similarity"] is None
    assert validate_document(data) == []


def test_a_forced_page_whose_layer_already_needed_ocr_uses_the_ocr_as_before(eight_pages, tmp_path, monkeypatch):
    """Caso de la revista, PDF 79: una capa casi vacía («77 HUMOR») no sirve para la página impresa.

    Sin forzar, esa página ya iba a OCR; al forzarla, su página impresa debe salir igual, del OCR.
    """
    real = pipeline.extract_page

    def extract(page, n):
        result = real(page, n)
        if n != 4:
            return result
        top = min(result.lines, key=lambda line: line.top)
        stub = replace(top, text="99 HUMOR")
        return replace(result, text=stub.text, lines=(stub,), char_count=len(stub.text))

    monkeypatch.setattr(pipeline, "extract_page", extract)
    plain = load(process_pdf(eight_pages, tmp_path / "capa").output_path)
    assert plain["pages"][3]["text_source"] == "ocr"  # la capa no pasa la comprobación
    forced = load(process_pdf(eight_pages, tmp_path / "ocr", config=ProcessConfig(force_ocr=((1, 8),))).output_path)
    [cached] = list((tmp_path / "ocr").glob(".trabajo/*/pagina_00004.json"))
    assert json.loads(cached.read_text(encoding="utf-8"))["layer_edge_lines"] is None
    assert printed(forced) == printed(plain)
    assert validate_document(forced) == []
