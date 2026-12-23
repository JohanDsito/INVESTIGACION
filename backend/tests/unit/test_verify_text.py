"""Funciones puras del verificador de citas (tarea 6 del Paso 3, CLAUDE.md §14, decisión 7)."""

import pytest

from api.search.verify import (
    MATCH,
    NOT_FOUND,
    PARTIAL,
    align,
    normalize,
    split_pieces,
    verdict_for,
)


def test_normalize_drops_case_accents_punctuation_and_extra_spaces():
    norm, _ = normalize("«La Educación»,  en   Colombia…")
    assert norm == "la educacion en colombia"


def test_normalize_expands_ligatures():
    assert normalize("la ﬁlosofía")[0] == "la filosofia"


def test_normalize_joins_words_hyphenated_at_a_line_break():
    assert normalize("la educa-\nción pública")[0] == "la educacion publica"
    assert normalize("socio-económico")[0] == "socio economico"  # guion dentro de la línea: dos palabras


def test_normalize_maps_every_character_back_to_the_original():
    text = "«La Educación», ﬁn"
    norm, positions = normalize(text)
    assert len(norm) == len(positions)
    start = norm.index("educacion")
    end = start + len("educacion")
    assert text[positions[start] : positions[end - 1] + 1] == "Educación"
    assert text[positions[norm.index("fin")]] == "ﬁ"


def test_align_finds_an_exact_quote_inside_a_longer_text():
    long = "primero viene otra cosa y luego la cita que buscamos aqui y despues sigue el texto"
    ratio, start, end = align("la cita que buscamos aqui", long)
    assert ratio == pytest.approx(1.0)
    assert long[start:end] == "la cita que buscamos aqui"


def test_align_tolerates_ocr_errors():
    long = "texto previo some fonctions of nunliiative analysis in social research y algo mas"
    ratio, start, end = align("some functions of qualitative analysis in social research", long)
    assert 0.75 <= ratio < 0.95
    assert long[start:end].startswith("some fonctions")
    assert long[start:end].endswith("research")


def test_align_handles_insertions_that_change_the_length():
    long = "antes el capital cultural heredado de la familia obrera despues"
    ratio, start, end = align("el capital heredado de la familia", long)
    assert long[start:end] == "el capital cultural heredado de la familia"
    assert 0.75 <= ratio < 0.95


def test_align_of_unrelated_text_is_low():
    ratio, _, _ = align("la reforma curricular de mil novecientos noventa y cuatro",
                        "el habitus es un sistema de disposiciones duraderas y transferibles")  # fmt: skip
    assert ratio < 0.6


def test_short_quotes_are_one_piece():
    assert split_pieces("una cita corta") == ["una cita corta"]


def test_long_quotes_are_split_at_word_boundaries():
    words = [f"palabra{i}" for i in range(200)]
    quote = " ".join(words)
    pieces = split_pieces(quote, max_chars=400)
    assert len(pieces) > 1
    assert all(len(normalize(p)[0]) <= 400 for p in pieces)
    assert " ".join(pieces).split() == words  # no se pierde ni se repite nada
    lengths = [len(p) for p in pieces]
    assert max(lengths) - min(lengths) < 40  # trozos parecidos, no uno diminuto al final


@pytest.mark.parametrize(
    ("similarity", "verdict"),
    [(100, MATCH), (95, MATCH), (94.9, PARTIAL), (75, PARTIAL), (74.9, NOT_FOUND), (0, NOT_FOUND)],
)
def test_verdicts(similarity, verdict):
    assert verdict_for(similarity) == verdict


def test_verdict_labels():
    assert (MATCH, PARTIAL, NOT_FOUND) == ("coincide", "coincide en parte: revisar", "no encontrada: no verificada")
