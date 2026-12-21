"""Páginas de un resultado: etiquetas para citar, posición → página y fragmentos repetidos."""

import pytest

from api.search.pages import (
    PageRef,
    is_overlap_duplicate,
    page_label,
    pages_label,
    pages_for_offsets,
    segment_regions,
    word_spans,
)


def ref(pdf, printed=None, conf="high", review=False, raw=None):
    return PageRef(pdf_page=pdf, printed_page=printed, confidence=conf, needs_review=review, raw=raw)


# --- Etiquetas: nunca una página dudosa como segura (regla "mejor nulo que equivocado") ---


@pytest.mark.parametrize(
    ("page", "label"),
    [
        (ref(40, "44"), "p. 44"),
        (ref(40, "44", "manual"), "p. 44"),
        (ref(40, "xii"), "p. xii"),
        (ref(40, "44", "inferred"), "p. 44 (inferida)"),
        (ref(40, "130", "inferred", raw="13 O"), "p. 130 (inferida; se leyó «13 O»)"),
        (ref(40, None, "none"), "sin página impresa (PDF 40)"),
        (ref(40, "44", "high", review=True), "p. 44 · por verificar"),
        (ref(40, None, "none", review=True), "sin página impresa (PDF 40) · por verificar"),
    ],
)
def test_page_label(page, label):
    assert page_label(page) == label


def test_pages_label_joins_a_sure_consecutive_range():
    assert pages_label([ref(40, "44"), ref(41, "45")]) == "pp. 44–45"


def test_pages_label_lists_each_page_when_one_is_doubtful():
    assert pages_label([ref(40, "44"), ref(41, "45", "inferred")]) == "p. 44; p. 45 (inferida)"


def test_pages_label_does_not_join_non_consecutive_pages():
    assert pages_label([ref(40, "44"), ref(42, "50")]) == "p. 44; p. 50"


def test_pages_label_single_and_empty():
    assert pages_label([ref(40, "44")]) == "p. 44"
    assert pages_label([]) == ""


# --- Posición en el fragmento → página -------------------------------------------------


def test_segment_regions_ignore_how_lines_were_joined():
    # El fragmento une líneas con " " o "\n\n"; la página, con "\n".
    chunk = "uno dos\n\ntres cuatro cinco"
    segments = ["uno\ndos\ntres", "cuatro\ncinco"]
    regions = segment_regions(chunk, segments)
    assert [chunk[a:b] for a, b in regions] == ["uno dos\n\ntres ", "cuatro cinco"]


def test_segment_regions_detect_a_mismatch():
    with pytest.raises(ValueError):
        segment_regions("uno dos", ["uno", "tres"])


def test_pages_for_offsets():
    chunk = "uno dos tres cuatro"
    regions = segment_regions(chunk, ["uno dos", "tres cuatro"])
    pages = [ref(40, "44"), ref(41, "45")]
    assert pages_for_offsets(regions, pages, [(4, 7)]) == [pages[0]]  # "dos"
    assert pages_for_offsets(regions, pages, [(8, 12)]) == [pages[1]]  # "tres"
    assert pages_for_offsets(regions, pages, [(0, 3), (13, 19)]) == pages


# --- Palabras y resaltado ---------------------------------------------------------------


def test_word_spans():
    text = "La «educación», socio-económica; 1994."
    spans = word_spans(text)
    assert [text[a:b] for a, b in spans] == ["La", "educación", "socio", "económica", "1994"]


# --- Fragmentos repetidos por el solapamiento ---------------------------------------------


def test_overlap_duplicate_when_both_match_only_in_the_shared_part():
    a = "texto anterior. Frase compartida."
    b = "Frase compartida. Texto nuevo."
    overlap = len("Frase compartida.")
    assert is_overlap_duplicate(a, [(16, 21)], b, [(0, 5)], overlap)


def test_not_duplicate_when_the_next_chunk_also_matches_outside():
    a = "texto anterior. Frase compartida."
    b = "Frase compartida. Frase nueva."
    overlap = len("Frase compartida.")
    assert not is_overlap_duplicate(a, [(16, 21)], b, [(0, 5), (18, 23)], overlap)


def test_not_duplicate_without_overlap():
    assert not is_overlap_duplicate("a b", [(0, 1)], "a c", [(0, 1)], 0)
