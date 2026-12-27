"""Tarea 1: extracción de texto por página con pypdfium2 (PDF con capa de texto)."""

import pytest

from processor.extract import extract_pages

pytestmark = pytest.mark.fixtures_required


@pytest.fixture(scope="module")
def respuestas(respuestas_pdf):
    return extract_pages(respuestas_pdf)


@pytest.fixture(scope="module")
def oficio(oficio_pdf):
    return extract_pages(oficio_pdf)


def top_line(page):
    return min(page.lines, key=lambda line: line.top)


def test_page_counts(respuestas, oficio):
    assert len(respuestas) == 176
    assert len(oficio) == 373


def test_pdf_page_numbers_are_one_based_and_consecutive(respuestas):
    assert [p.pdf_page for p in respuestas] == list(range(1, 177))


def test_respuestas_page_40_header_is_topmost_line(respuestas):
    header = top_line(respuestas[39]).text
    assert "44" in header
    assert "RESPUESTAS" in header


def test_respuestas_page_41_header_ends_in_45(respuestas):
    assert top_line(respuestas[40]).text.rstrip().endswith("45")


def test_oficio_page_201_header_contains_200(oficio):
    assert "200" in top_line(oficio[200]).text


def test_known_phrases_are_on_expected_pages(respuestas, oficio):
    assert "se practica mucho la objetivación del enfoque sociológico" in respuestas[39].text
    assert "no es susceptible de ser" in oficio[11].text


def test_pages_without_text_layer(respuestas):
    for n in (1, 2, 3, 5, 6, 7):
        page = respuestas[n - 1]
        assert page.char_count == 0, n
        assert page.text == ""
        assert page.lines == ()


def test_line_coordinates_are_normalized(respuestas, oficio):
    for page in (respuestas[39], respuestas[175], oficio[200]):
        assert page.lines
        for line in page.lines:
            assert 0.0 <= line.top <= line.bottom <= 1.0, (page.pdf_page, line)


def test_lines_have_no_line_breaks_and_text_is_their_join(respuestas):
    page = respuestas[39]
    for line in page.lines:
        assert "\n" not in line.text and "\r" not in line.text
    assert page.text == "\n".join(line.text for line in page.lines)


def test_restrepo_page_3_keeps_its_windows_1252_quotes(restrepo_pdf):
    """Paso 4, tarea 7: la PDF 3 tiene dos comillas con códigos 0x93 y 0x94. PDFium las cuenta como
    caracteres pero las deja fuera de su texto; antes eso rechazaba el libro entero."""
    pages = extract_pages(restrepo_pdf)
    assert len(pages) == 257
    text = pages[2].text
    assert "\u201c" in text and "\u201d" in text  # “ y ”
    assert not any(0x80 <= ord(ch) <= 0x9F for p in pages for ch in p.text)
