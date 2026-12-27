"""Forzar OCR en páginas elegidas (Paso 4, tarea 7; decisión del 27 dic. 2026).

Rangos de páginas del PDF («95-119,290») y parecido entre el OCR y la capa de texto original.
"""

import pytest

from processor.ocr import layer_similarity
from processor.page_ranges import PageRangeError, check_ranges, parse_page_ranges, ranges_to_pages


# --- rangos -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2", ((2, 2),)),
        ("95-119,290", ((95, 119), (290, 290))),
        (" 95 - 119 , 290 ", ((95, 119), (290, 290))),
        ("290,95-119", ((95, 119), (290, 290))),  # se ordenan
        ("5-8,7-10", ((5, 10),)),  # los que se tocan o se solapan se unen
        ("5-8,9", ((5, 9),)),
        ("3-3", ((3, 3),)),
        ("95–119", ((95, 119),)),  # guion largo, como lo escribe Word
    ],
)
def test_parse_page_ranges(text, expected):
    assert parse_page_ranges(text) == expected


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", "No se indicó ninguna página"),
        ("0", "Las páginas del PDF empiezan en 1"),
        ("a", "«a» no es una página ni un rango"),
        ("5-3", "El rango «5-3» va hacia atrás"),
        ("1,,2", "«» no es una página ni un rango"),
        ("1-2-3", "«1-2-3» no es una página ni un rango"),
    ],
)
def test_parse_page_ranges_rejects_with_a_message_in_spanish(text, message):
    with pytest.raises(PageRangeError) as exc:
        parse_page_ranges(text)
    assert message in str(exc.value)


def test_ranges_to_pages():
    assert ranges_to_pages(((2, 4), (7, 7))) == frozenset({2, 3, 4, 7})
    assert ranges_to_pages(()) == frozenset()


def test_check_ranges_against_the_page_count():
    check_ranges(((1, 3),), 3)
    with pytest.raises(PageRangeError) as exc:
        check_ranges(((2, 5),), 3)
    assert "La página 5 no existe: el PDF tiene 3 páginas." in str(exc.value)


# --- parecido con la capa original --------------------------------------------------------------


def test_identical_texts_are_100():
    assert layer_similarity("El campo escolar.", "El campo escolar.") == 100.0


def test_case_accents_punctuation_and_line_breaks_do_not_count():
    assert layer_similarity("El CAMPO,\nescolar", "el campo escolar.") == 100.0
    assert layer_similarity("educación", "educacion") == 100.0


def test_glued_words_lower_the_similarity():
    """La capa de Google pega palabras («presidentedel consejode»): el OCR las separa."""
    value = layer_similarity("el presidentedel consejode estado", "el presidente del consejo de estado")
    assert 0 < value < 100


def test_a_missing_line_lowers_the_similarity():
    layer = "uno dos tres cuatro cinco seis siete ocho nueve diez"
    ocr = "uno dos tres cuatro cinco"
    assert layer_similarity(layer, ocr) == pytest.approx(66.7, abs=0.1)


def test_empty_texts():
    assert layer_similarity("", "") == 100.0
    assert layer_similarity("algo", "") == 0.0
    assert layer_similarity("", "algo") == 0.0


def test_similarity_is_rounded_to_one_decimal():
    value = layer_similarity("a b c", "a b d")
    assert value == round(value, 1)


# --- página impresa de una página forzada: con la capa original ---------------------------------

from processor.printed_page import Confidence, PrintedPage, merge_forced_printed  # noqa: E402


def pp(n, label, conf=Confidence.HIGH, line=0, raw=None, review=False):
    value = int(label) if label and label.isdigit() else None
    return PrintedPage(n, label, value, "arabic" if label else None, conf, review, line if label else None,
                       raw if raw is not None else label)  # fmt: skip


NULL = Confidence.NONE


def test_same_number_keeps_the_layer_reading_and_the_ocr_line():
    """El número es el de la capa; la línea que la limpieza quita es la del texto del OCR."""
    layer = [pp(1, "47", raw="-47-", line=0)]
    ocr = [pp(1, "47", Confidence.INFERRED, line=3, raw="4 7")]
    [r] = merge_forced_printed(layer, ocr, {1})
    assert (r.printed_page, r.confidence, r.raw, r.source_line, r.needs_review) == ("47", Confidence.HIGH, "-47-", 3, False)


def test_different_numbers_leave_the_page_null_and_to_review():
    [r] = merge_forced_printed([pp(1, "47")], [pp(1, "41")], {1})
    assert r.printed_page is None and r.printed_value is None and r.style is None
    assert r.confidence is NULL and r.needs_review is True and r.source_line is None


def test_ocr_without_number_keeps_the_layer_number_without_a_line_to_remove():
    """El OCR leyó mal el número («=p»): vale el de la capa; no hay línea del OCR que señalar."""
    [r] = merge_forced_printed([pp(1, "47")], [pp(1, None, NULL, review=True)], {1})
    assert (r.printed_page, r.confidence, r.source_line) == ("47", Confidence.HIGH, None)


def test_layer_without_number_stays_null_even_if_the_ocr_has_one():
    """La página se detecta con la capa: el número que solo da el OCR no se toma."""
    [r] = merge_forced_printed([pp(1, None, NULL, review=True)], [pp(1, "47")], {1})
    assert r.printed_page is None and r.needs_review is True


def test_pages_not_forced_keep_the_layer_detection():
    layer = [pp(1, "46"), pp(2, "47")]
    ocr = [pp(1, "99"), pp(2, "47")]
    merged = merge_forced_printed(layer, ocr, {2})
    assert merged[0] == layer[0]


def test_manual_pages_are_not_touched():
    manual = PrintedPage(1, "12", 12, "arabic", Confidence.MANUAL, False, None, None)
    [r] = merge_forced_printed([manual], [pp(1, "99")], {1})
    assert r == manual
