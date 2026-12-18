"""Tarea 7 (integración): proceso completo, JSON de salida, reanudación e idempotencia."""

import json

import pytest

from processor.ocr import find_tesseract
from processor.output import validate_document
from processor.pipeline import ProcessConfig, process_pdf

pytestmark = [pytest.mark.fixtures_required, pytest.mark.tesseract]

if find_tesseract() is None:
    pytest.skip("Tesseract no está instalado: el proceso completo necesita OCR", allow_module_level=True)


class Interrupt(Exception):
    pass


@pytest.fixture(scope="module")
def respuestas_run(respuestas_pdf, tmp_path_factory):
    out = tmp_path_factory.mktemp("salida_a")
    events = []
    result = process_pdf(respuestas_pdf, out, doc_id="DOC-900", on_progress=events.append)
    return out, result, events


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_end_to_end_respuestas(respuestas_run):
    out, result, events = respuestas_run
    data = load(result.output_path)
    assert result.output_path.parent == out
    assert validate_document(data) == []
    assert data["document"]["page_count"] == 176
    assert data["document"]["doc_id"] == "DOC-900"
    pages = {p["pdf_page"]: p for p in data["pages"]}
    assert pages[40]["printed"]["page"] == "44" and pages[40]["printed"]["confidence"] == "high"
    assert "44 RESPUESTAS" not in pages[40]["clean"]["text"]
    # Las páginas sin capa de texto pasan por OCR y guardan las coordenadas de cada palabra.
    for n in (1, 2, 3, 5, 6, 7):
        assert pages[n]["text_source"] == "ocr"
        assert pages[n]["ocr"]["dpi"] == 300
    assert all(pages[n]["text_source"] == "pdf_text_layer" for n in range(8, 177))
    assert data["chunks"][0]["chunk_id"] == "DOC-900-00001"
    phrase = "se practica mucho la objetivación del enfoque sociológico"
    assert any(phrase in c["text"] for c in data["chunks"])


def test_progress_reports_every_page(respuestas_run):
    _, result, events = respuestas_run
    assert [e.done for e in events] == list(range(1, 177))
    assert all(e.total == 176 and not e.reused for e in events)
    assert sum(e.ocr for e in events) == 6
    assert result.pages_processed == 176 and result.pages_reused == 0


def test_rerun_reuses_all_pages_and_gives_identical_output(respuestas_pdf, respuestas_run):
    out, first, _ = respuestas_run
    before = first.output_path.read_bytes()
    events = []
    second = process_pdf(respuestas_pdf, out, doc_id="DOC-900", on_progress=events.append)
    assert all(e.reused for e in events)
    assert second.pages_reused == 176 and second.pages_processed == 0
    assert second.output_path.read_bytes() == before


def test_resume_after_interruption(respuestas_pdf, respuestas_run, tmp_path):
    _, uninterrupted, _ = respuestas_run

    def stop_at_50(event):
        if event.done == 50:
            raise Interrupt

    with pytest.raises(Interrupt):
        process_pdf(respuestas_pdf, tmp_path, doc_id="DOC-900", on_progress=stop_at_50)
    assert not (tmp_path / uninterrupted.output_path.name).exists()  # sin JSON final a medias

    events = []
    resumed = process_pdf(respuestas_pdf, tmp_path, doc_id="DOC-900", on_progress=events.append)
    assert [e.reused for e in events] == [True] * 50 + [False] * 126
    assert resumed.output_path.read_bytes() == uninterrupted.output_path.read_bytes()


def test_corrupt_page_cache_is_reprocessed(respuestas_pdf, respuestas_run, tmp_path):
    _, uninterrupted, _ = respuestas_run
    process_pdf(respuestas_pdf, tmp_path, doc_id="DOC-900")
    work = next((tmp_path / ".trabajo").iterdir())
    (work / "pagina_00010.json").write_text("{ roto", encoding="utf-8")
    events = []
    again = process_pdf(respuestas_pdf, tmp_path, doc_id="DOC-900", on_progress=events.append)
    assert [e.pdf_page for e in events if not e.reused] == [10]
    assert again.output_path.read_bytes() == uninterrupted.output_path.read_bytes()


def test_changing_ocr_config_uses_a_new_work_folder(image_only_pdf, tmp_path):
    process_pdf(image_only_pdf, tmp_path, config=ProcessConfig(ocr_lang="spa"))
    events = []
    process_pdf(image_only_pdf, tmp_path, config=ProcessConfig(ocr_lang="spa+eng"), on_progress=events.append)
    assert not any(e.reused for e in events)
    assert len(list((tmp_path / ".trabajo").iterdir())) == 2


def test_manual_rules_are_applied_and_recorded(respuestas_pdf, tmp_path):
    rules = tmp_path / "ajuste.json"
    rules.write_text(
        json.dumps({"rules": [{"pdf_from": 36, "pdf_to": 36, "first_printed": "39", "note": "Primera parte"}]}),
        encoding="utf-8",
    )
    result = process_pdf(respuestas_pdf, tmp_path / "salida", manual_rules_path=rules)
    data = load(result.output_path)
    page = next(p for p in data["pages"] if p["pdf_page"] == 36)
    assert page["printed"]["page"] == "39" and page["printed"]["confidence"] == "manual"
    assert data["manual_rules"] == [{"pdf_from": 36, "pdf_to": 36, "first_printed": "39", "note": "Primera parte"}]
    assert data["document"]["printed_page_summary"]["manual"] == 1


def test_oficio_end_to_end(oficio_pdf, tmp_path):
    result = process_pdf(oficio_pdf, tmp_path)
    data = load(result.output_path)
    assert validate_document(data) == []
    assert data["document"]["page_count"] == 373
    assert data["document"]["doc_id"] is None
    assert data["chunks"][0]["chunk_id"].startswith(data["document"]["sha256"][:12])
    ocr_pages = [p["pdf_page"] for p in data["pages"] if p["text_source"] == "ocr"]
    assert ocr_pages == [27, 83, 99, 129, 205, 327, 345, 351]  # se conserva el OCR de ABBYY en el resto
