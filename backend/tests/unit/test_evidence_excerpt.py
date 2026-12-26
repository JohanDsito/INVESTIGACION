"""Página exacta del extracto que el investigador marca dentro de un fragmento (Paso 4, tarea 1)."""

import pytest

from api.evidences import EvidenceError, locate_excerpt
from api.search.pages import PageRef

P11 = PageRef(1, "11", "high")
P12 = PageRef(2, "12", "inferred", raw="1 2")
P13 = PageRef(3, None, "none")

# Fragmento que cruza de la página 1 a la 2: el separador entre páginas es otro en el fragmento.
SEG1 = "el campo científico es\nun espacio de luchas."
SEG2 = "La autonomía del campo depende\nde su historia."
CHUNK = "el campo científico es un espacio de luchas. La autonomía del campo depende de su historia."
PAGES = [(P11, SEG1), (P12, SEG2)]


def test_excerpt_inside_one_page_gives_only_that_page():
    found = locate_excerpt(CHUNK, PAGES, "un espacio de luchas")
    assert found.pages == (P11,)
    assert found.text == "un espacio de luchas"
    assert CHUNK[found.start : found.end] == found.text
    assert found.exact_pages


def test_excerpt_on_the_second_page_gives_the_second_page_not_the_whole_chunk():
    found = locate_excerpt(CHUNK, PAGES, "depende de su historia")
    assert found.pages == (P12,)


def test_excerpt_that_crosses_pages_gives_both():
    found = locate_excerpt(CHUNK, PAGES, "de luchas. La autonomía")
    assert found.pages == (P11, P12)


def test_whitespace_of_the_selection_does_not_matter_but_the_saved_text_is_the_chunks():
    found = locate_excerpt(CHUNK, PAGES, "  un   espacio\nde\tluchas ")
    assert found.text == "un espacio de luchas"


def test_excerpt_not_in_the_chunk_is_rejected_in_spanish():
    with pytest.raises(EvidenceError, match="no está en el fragmento"):
        locate_excerpt(CHUNK, PAGES, "un espacio de juego")


@pytest.mark.parametrize("excerpt", ["", "   ", "\n"])
def test_empty_excerpt_is_rejected(excerpt):
    with pytest.raises(EvidenceError, match="vacío"):
        locate_excerpt(CHUNK, PAGES, excerpt)


def test_no_tolerance_for_other_letters():
    # Mayúsculas, tildes y signos cuentan: lo guardado debe ser el texto real (R2).
    with pytest.raises(EvidenceError):
        locate_excerpt(CHUNK, PAGES, "un espacio de Luchas")
    with pytest.raises(EvidenceError):
        locate_excerpt(CHUNK, PAGES, "la autonomia del campo")


def test_repeated_excerpt_on_different_pages_needs_the_position():
    with pytest.raises(EvidenceError, match="aparece 2 veces"):
        locate_excerpt(CHUNK, PAGES, "campo")
    second = CHUNK.index("campo", 10)
    assert locate_excerpt(CHUNK, PAGES, "campo", start_hint=second).pages == (P12,)
    assert locate_excerpt(CHUNK, PAGES, "campo", start_hint=0).pages == (P11,)


def test_repeated_excerpt_on_the_same_page_takes_the_first():
    seg = "la doxa y la doxa"
    found = locate_excerpt(seg, [(P13, seg)], "doxa")
    assert (found.start, found.pages) == (3, (P13,))


def test_position_hint_picks_the_nearest_occurrence():
    seg = "la doxa y la doxa"
    assert locate_excerpt(seg, [(P13, seg)], "doxa", start_hint=12).start == 13


def test_without_page_correspondence_all_pages_are_kept_and_marked_not_exact():
    found = locate_excerpt("texto que no es el de sus páginas", PAGES, "que no es")
    assert found.pages == (P11, P12)
    assert not found.exact_pages
