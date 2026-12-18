"""Tarea 3 (integración): OCR real con Tesseract sobre el PDF solo-imagen."""

import re
from difflib import SequenceMatcher

import pytest

from processor.extract import extract_pages
from processor.ocr import find_tesseract, ocr_pdf_page

pytestmark = [pytest.mark.fixtures_required, pytest.mark.tesseract]

if find_tesseract() is None:
    pytest.skip("Tesseract no está instalado: se omiten las pruebas de OCR", allow_module_level=True)


def normalize(text: str) -> str:
    text = text.replace("￾", "")
    return re.sub(r"\s+", " ", text).strip()


@pytest.fixture(scope="module")
def ocr_results(image_only_pdf, image_only_source_pages):
    return [ocr_pdf_page(image_only_pdf, n) for n in range(1, len(image_only_source_pages) + 1)]


@pytest.fixture(scope="module")
def original_pages(respuestas_pdf, image_only_source_pages):
    pages = extract_pages(respuestas_pdf)
    return [pages[n - 1] for n in image_only_source_pages]


def test_ocr_text_matches_original_text_layer(ocr_results, original_pages):
    for result, original in zip(ocr_results, original_pages):
        ratio = SequenceMatcher(None, normalize(result.page.text), normalize(original.text)).ratio()
        assert ratio >= 0.95, (original.pdf_page, round(ratio, 3))


def test_ocr_header_is_topmost_line(ocr_results):
    header = min(ocr_results[0].page.lines, key=lambda line: line.top).text
    assert "44" in header and "RESPUESTAS" in header


def test_every_word_has_a_box_inside_the_image(ocr_results):
    for result in ocr_results:
        assert len(result.words) > 100
        for w in result.words:
            assert w.text.strip()
            assert 0 <= w.left and 0 <= w.top
            assert w.left + w.width <= result.image_width
            assert w.top + w.height <= result.image_height
            assert 0 <= w.conf <= 100


def test_ocr_metadata(ocr_results):
    result = ocr_results[0]
    assert result.dpi == 300
    assert result.lang == "spa+eng+fra"
    assert result.page.pdf_page == 1
