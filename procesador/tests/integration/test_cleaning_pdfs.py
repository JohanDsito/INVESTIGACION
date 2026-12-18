"""Tarea 5 (integración): limpieza sobre los PDF de prueba."""

import pytest

from processor.cleaning import SOFT_HYPHEN, clean_pages, header_signature
from processor.extract import extract_pages
from processor.printed_page import detect_printed_pages

pytestmark = pytest.mark.fixtures_required


def run(path):
    pages = extract_pages(path)
    return {c.pdf_page: c for c in clean_pages(pages, detect_printed_pages(pages))}


@pytest.fixture(scope="module")
def respuestas(respuestas_pdf):
    return run(respuestas_pdf)


@pytest.fixture(scope="module")
def oficio(oficio_pdf):
    return run(oficio_pdf)


def test_respuestas_headers_removed_body_kept(respuestas):
    assert "44 RESPUESTAS" not in respuestas[40].text
    assert "SOCIOANÁLISIS 45" not in respuestas[41].text
    assert "se practica mucho la objetivación del enfoque sociológico" in respuestas[40].text


def test_no_page_starts_with_the_running_header(respuestas, oficio):
    for page in respuestas.values():
        if page.lines:
            assert header_signature(page.lines[0].text) != "RESPUESTAS", page.pdf_page
    for page in oficio.values():
        if page.lines:
            assert "OFICIO DE" not in header_signature(page.lines[0].text), page.pdf_page


def test_chapter_title_is_kept(respuestas):
    assert respuestas[37].lines[0].text == "1. La sociología como socioanálisis"


def test_oficio_split_header_with_wrong_number_removed(oficio):
    first = oficio[208].lines[0].text
    assert first != "22 7"
    assert "LA CONSTRUCCIÓN DEL OBJETO" not in first


def test_no_soft_hyphen_markers_left(respuestas, oficio):
    for book in (respuestas, oficio):
        assert not any(SOFT_HYPHEN in page.text for page in book.values())


def test_word_cut_across_pages_is_joined(respuestas):
    assert respuestas[13].lines[-1].text.endswith("intención")
    assert respuestas[14].lines[0].text.startswith("y causa")
