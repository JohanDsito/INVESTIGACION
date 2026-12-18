"""Tarea 6 (integración): fragmentos de los PDF de prueba."""

import re

import pytest

from processor.chunking import ChunkConfig, build_document, chunk_document
from processor.cleaning import clean_pages
from processor.extract import extract_pages
from processor.printed_page import detect_printed_pages

pytestmark = pytest.mark.fixtures_required


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def run(path):
    pages = extract_pages(path)
    info = detect_printed_pages(pages)
    clean = clean_pages(pages, info)
    doc = build_document(clean)
    return clean, doc, chunk_document(doc, info, ChunkConfig(), doc_id="DOC-T")


@pytest.fixture(scope="module")
def respuestas(respuestas_pdf):
    return run(respuestas_pdf)


@pytest.fixture(scope="module")
def oficio(oficio_pdf):
    return run(oficio_pdf)


@pytest.mark.parametrize("book", ["respuestas", "oficio"])
def test_chunks_cover_all_text_within_size(book, request):
    clean, doc, chunks = request.getfixturevalue(book)
    assert chunks
    covered = set()
    for c in chunks:
        assert 0 < len(c.text) <= 1000
        assert c.pdf_page_start <= c.pdf_page_end
        covered.update(range(c.doc_start, c.doc_end))
    assert all(i in covered for i, ch in enumerate(doc.text) if not ch.isspace())


@pytest.mark.parametrize("book", ["respuestas", "oficio"])
def test_page_spans_match_clean_page_text(book, request):
    clean, doc, chunks = request.getfixturevalue(book)
    by_page = {p.pdf_page: p for p in clean}
    for c in chunks:
        pieces = [by_page[s.pdf_page].text[s.char_start : s.char_end] for s in c.page_spans]
        assert norm(" ".join(pieces)) == norm(c.text), c.chunk_id


def test_known_phrase_fragment_includes_its_printed_page(respuestas):
    _, _, chunks = respuestas
    phrase = "se practica mucho la objetivación del enfoque sociológico"
    hits = [c for c in chunks if phrase in c.text]
    assert hits
    for c in hits:
        assert 40 in {s.pdf_page for s in c.page_spans}
        assert int(c.printed_page_start) <= 44 <= int(c.printed_page_end)


def test_some_chunks_cross_pages_and_keep_both_ends(respuestas):
    _, _, chunks = respuestas
    crossing = [c for c in chunks if c.pdf_page_start != c.pdf_page_end]
    assert crossing
    c = next(c for c in crossing if c.pdf_page_start == 40)
    assert (c.printed_page_start, c.printed_page_end) == ("44", "45")


def test_chunking_is_deterministic(respuestas_pdf, respuestas):
    _, _, first = respuestas
    _, _, second = run(respuestas_pdf)
    assert first == second
