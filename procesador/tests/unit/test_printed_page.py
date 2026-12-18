"""Tarea 4b (unitarias): detección de la página impresa con secuencias sintéticas.

Regla del proyecto: "mejor nulo que equivocado". Un número dudoso nunca sale con confianza alta.
"""

import json

import pytest

from processor.extract import Line, PageText
from processor.printed_page import (
    Confidence,
    ManualRule,
    detect_printed_pages,
    edge_candidates,
    load_manual_rules,
    roman_to_int,
)

BODY = "texto del cuerpo de la página sin números"


def page(n: int, header: str | None = None, footer: str | None = None, blank: bool = False) -> PageText:
    lines: list[Line] = []
    if not blank:
        if header is not None:
            lines.append(Line(header, top=0.05, bottom=0.07, left=0.1, right=0.9))
        for i in range(4):
            top = 0.15 + i * 0.15
            lines.append(Line(BODY, top=top, bottom=top + 0.02, left=0.1, right=0.9))
        if footer is not None:
            lines.append(Line(footer, top=0.93, bottom=0.95, left=0.45, right=0.55))
    text = "\n".join(line.text for line in lines)
    return PageText(pdf_page=n, text=text, lines=tuple(lines), char_count=len(text), width=400, height=600)


def running_header(printed: int, title: str = "TÍTULO DEL CAPÍTULO") -> str:
    """Encabezado alterno: par a la izquierda con el nombre del libro, impar a la derecha con el capítulo."""
    return f"{printed} RESPUESTAS" if printed % 2 == 0 else f"{title} {printed}"


def book(offset_by_page: dict[int, int | None], n_pages: int) -> list[PageText]:
    """offset_by_page[n] = desfase de la página n; None = página sin número."""
    pages = []
    for n in range(1, n_pages + 1):
        off = offset_by_page.get(n)
        pages.append(page(n, header=None if off is None else running_header(n + off)))
    return pages


def result_map(pages, **kwargs):
    return {r.pdf_page: r for r in detect_printed_pages(pages, **kwargs)}


# ---------------------------------------------------------------- candidatos


@pytest.mark.parametrize(
    "line, expected",
    [
        ("44 RESPUESTAS", 44),
        ("LA SOCIOLOGÍA COMO SOCIOANÁLISIS 45", 45),
        ("12 2 RESPUESTAS", 122),  # dígitos separados
        ("LA RUPTURA 19 9", 199),
        ("13 O RESPUESTAS", 130),  # O leída en lugar de 0
        ("PARA UNA REALPOLITIK DE LA RAZÓN I 33", 133),  # I leída en lugar de 1
        ("72RESPUESTAS", 72),  # número pegado
        ("PARA UNA REALPOLITIK DE LA RAZÓN145", 145),
        ("HABITUS, ILL LISIO Y RACIONALIDAD 91.", 91),  # punto final
        ("203", 203),
    ],
)
def test_edge_candidates_arabic(line, expected):
    values = {c.value for c in edge_candidates(line) if c.style == "arabic"}
    assert expected in values


@pytest.mark.parametrize(
    "line",
    [
        "texto del cuerpo de la página sin números",
        "(Gouldner 1970), Garfinkel (1967)",  # años entre paréntesis
        "pp. 12-14.",
        "lo que dijo",  # "lo" no es un número
    ],
)
def test_edge_candidates_ignore_non_page_numbers(line):
    assert [c for c in edge_candidates(line) if c.style == "arabic"] == []


@pytest.mark.parametrize(
    "line, value, clean",
    [
        ("44 RESPUESTAS", 44, True),
        ("HABITUS, ILLUSIO Y RACIONALIDAD 91.", 91, True),  # solo se quita el punto
        ("72RESPUESTAS", 72, True),  # dígitos leídos juntos, pegados al título
        ("13 O RESPUESTAS", 130, False),  # letra O convertida en 0
        ("PARA UNA REALPOLITIK DE LA RAZÓN I 33", 133, False),  # letra I convertida en 1
        ("12 2 RESPUESTAS", 122, False),  # dígitos separados unidos
        ("LA RUPTURA 19 9", 199, False),
    ],
)
def test_edge_candidates_mark_clean_readings(line, value, clean):
    matches = [c for c in edge_candidates(line) if c.style == "arabic" and c.value == value]
    assert matches and matches[0].clean is clean


def test_edge_candidates_roman():
    assert {c.value for c in edge_candidates("xii") if c.style == "roman"} == {12}
    assert {c.value for c in edge_candidates("PRÓLOGO xiv") if c.style == "roman"} == {14}


def test_roman_to_int():
    assert roman_to_int("xiv") == 14
    assert roman_to_int("XL") == 40
    assert roman_to_int("iiii") is None  # forma no canónica
    assert roman_to_int("abc") is None


# ---------------------------------------------------------------- secuencias


def test_constant_offset_all_high():
    pages = book({n: 4 for n in range(1, 21)}, 20)
    result = result_map(pages)
    for n in range(1, 21):
        assert result[n].printed_page == str(n + 4)
        assert result[n].confidence is Confidence.HIGH
        assert result[n].needs_review is False
        assert result[n].source_line == 0  # la línea del encabezado


def test_offset_changes_inside_book():
    offsets = {n: 3 for n in range(1, 11)} | {n: 7 for n in range(11, 21)}
    result = result_map(book(offsets, 20))
    assert result[10].printed_page == "13"
    assert result[11].printed_page == "18"
    assert all(r.confidence is Confidence.HIGH for r in result.values())


def test_unnumbered_page_between_same_offset_is_inferred():
    offsets = {n: 3 for n in range(1, 21)}
    offsets[10] = None
    result = result_map(book(offsets, 20))
    assert result[10].printed_page == "13"
    assert result[10].confidence is Confidence.INFERRED
    assert result[10].source_line is None


def test_blank_page_between_same_offset_is_inferred():
    pages = book({n: -1 for n in range(1, 21)}, 20)
    pages[9] = page(10, blank=True)
    result = result_map(pages)
    assert result[10].printed_page == "9"
    assert result[10].confidence is Confidence.INFERRED


def test_unnumbered_page_between_different_offsets_is_null():
    """Caso 'Primera parte' de Respuestas: entre +3 y +4 no se puede saber."""
    offsets = {n: 3 for n in range(1, 11)} | {n: 4 for n in range(12, 21)}
    result = result_map(book(offsets, 20))
    assert result[11].printed_page is None
    assert result[11].confidence is Confidence.NONE
    assert result[11].needs_review is True


def test_unnumbered_plate_that_shifts_offset_is_null():
    offsets = {n: 2 for n in range(1, 6)} | {n: 1 for n in range(7, 13)}
    result = result_map(book(offsets, 12))
    assert result[6].printed_page is None
    assert result[5].printed_page == "7" and result[7].printed_page == "8"


def test_isolated_ocr_error_is_never_trusted():
    """Caso PDF 9 de Respuestas: el encabezado dice 19 donde debería decir 12."""
    pages = book({n: 3 for n in range(1, 21)}, 20)
    pages[8] = page(9, header="19 RESPUESTAS")
    result = result_map(pages)
    assert result[9].printed_page == "12"
    assert result[9].confidence is Confidence.INFERRED
    assert result[9].needs_review is True  # el número visible contradice la secuencia


def test_ocr_error_at_offset_boundary_is_null():
    """Caso PDF 114 de Respuestas: inicio de capítulo con '199' entre desfases +12 y +15."""
    offsets = {n: 12 for n in range(1, 11)} | {n: 15 for n in range(12, 21)}
    pages = book(offsets, 20)
    pages[10] = page(11, footer="199")
    result = result_map(pages)
    assert result[11].printed_page is None
    assert result[11].needs_review is True


def test_repeated_wrong_number_on_distant_pages_is_rejected():
    """Caso '22 7' de El oficio: el mismo número erróneo aparece en páginas separadas."""
    pages = book({n: -1 for n in range(1, 41)}, 40)
    for n in (10, 20, 24, 36):
        pages[n - 1] = page(n, header="22 7")
    result = result_map(pages)
    for n in (10, 20, 24, 36):
        assert result[n].printed_page == str(n - 1)
        assert result[n].confidence is Confidence.INFERRED


@pytest.mark.parametrize("header", ["13 O RESPUESTAS", "1 3O RESPUESTAS"])
def test_corrected_characters_give_inferred_not_high(header):
    """Alta = lectura limpia. Si hubo que convertir letras en dígitos, queda inferida (R2)."""
    pages = book({n: 120 for n in range(1, 21)}, 20)
    pages[9] = page(10, header=header)
    result = result_map(pages)
    assert result[10].printed_page == "130"
    assert result[10].confidence is Confidence.INFERRED
    assert result[10].raw == header.replace(" RESPUESTAS", "")
    assert result[10].source_line == 0  # la línea sigue siendo el encabezado
    assert result[10].needs_review is False  # el número es correcto y lo confirma la secuencia


def test_joined_digit_groups_give_inferred():
    pages = book({n: 112 for n in range(1, 21)}, 20)
    pages[9] = page(10, header="12 2 RESPUESTAS")
    result = result_map(pages)
    assert result[10].printed_page == "122"
    assert result[10].confidence is Confidence.INFERRED
    assert result[10].raw == "12 2"


def test_glued_number_is_clean_and_high():
    pages = book({n: 62 for n in range(1, 21)}, 20)
    pages[9] = page(10, header="72RESPUESTAS")
    result = result_map(pages)
    assert result[10].printed_page == "72"
    assert result[10].confidence is Confidence.HIGH


def test_number_matching_the_sequence_at_the_foot_is_high():
    """Inicio de capítulo: número al pie, sin encabezado."""
    pages = book({n: 4 for n in range(1, 21)}, 20)
    pages[9] = page(10, footer="14")
    result = result_map(pages)
    assert result[10].printed_page == "14"
    assert result[10].confidence is Confidence.HIGH
    assert result[10].source_line == 4  # el pie es la última línea


def test_footnote_markers_do_not_override_headers():
    pages = []
    for n in range(1, 21):
        footnote = f"{n // 2} {n // 2 + 1}" if n % 2 else str(n - 3)  # números de nota que avanzan
        pages.append(page(n, header=running_header(n + 10), footer=footnote))
    result = result_map(pages)
    assert all(result[n].printed_page == str(n + 10) for n in range(1, 21))


def test_footnote_chain_without_headers_is_not_high():
    """Notas al pie 3, 4, 5 en páginas sin encabezado, rodeadas de páginas numeradas: no deben ganar."""
    pages = book({n: 10 for n in range(1, 21)}, 20)
    for n, note in ((9, "3"), (10, "4"), (11, "5")):
        pages[n - 1] = page(n, footer=note)
    result = result_map(pages)
    for n in (9, 10, 11):
        assert result[n].printed_page == str(n + 10)
        assert result[n].confidence is Confidence.INFERRED


def test_pages_before_first_and_after_last_number_are_null():
    offsets = {n: 2 for n in range(5, 16)}
    result = result_map(book(offsets, 20))
    for n in (1, 2, 3, 4, 16, 17, 18, 19, 20):
        assert result[n].printed_page is None, n
        assert result[n].confidence is Confidence.NONE


def test_single_numbered_page_without_support_is_null():
    pages = [page(n) for n in range(1, 6)]
    pages[2] = page(3, header="57 RESPUESTAS")
    result = result_map(pages)
    assert all(r.printed_page is None for r in result.values())


def test_document_without_numbers():
    result = result_map([page(n) for n in range(1, 4)])
    assert all(r.printed_page is None and r.needs_review for r in result.values())


def test_roman_prologue_then_arabic():
    pages = [page(n, footer=["ix", "x", "xi", "xii", "xiii", "xiv"][n - 1]) for n in range(1, 7)]
    pages += [page(n, header=running_header(n - 6)) for n in range(7, 17)]
    result = result_map(pages)
    assert [result[n].printed_page for n in range(1, 7)] == ["ix", "x", "xi", "xii", "xiii", "xiv"]
    assert all(result[n].style == "roman" for n in range(1, 7))
    assert [result[n].printed_page for n in range(7, 17)] == [str(v) for v in range(1, 11)]
    assert all(result[n].style == "arabic" for n in range(7, 17))


def test_unnumbered_roman_page_between_roman_pages_is_inferred_in_roman():
    labels = ["ix", "x", None, "xii", "xiii"]
    pages = [page(n, footer=lab) for n, lab in enumerate(labels, start=1)]
    result = result_map(pages)
    assert result[3].printed_page == "xi"
    assert result[3].confidence is Confidence.INFERRED


def test_printed_value_is_numeric():
    result = result_map(book({n: 4 for n in range(1, 11)}, 10))
    assert result[5].printed_value == 9


# ---------------------------------------------------------------- ajuste manual


def test_manual_rule_overrides_detection():
    offsets = {n: 3 for n in range(1, 11)} | {n: 4 for n in range(12, 21)}
    rules = [ManualRule(pdf_from=11, pdf_to=11, first_printed="14")]
    result = result_map(book(offsets, 20), manual_rules=rules)
    assert result[11].printed_page == "14"
    assert result[11].confidence is Confidence.MANUAL
    assert result[11].needs_review is False


def test_manual_rule_range_counts_up_and_can_force_null():
    pages = book({n: 3 for n in range(1, 11)}, 10)
    rules = [
        ManualRule(pdf_from=1, pdf_to=3, first_printed="v"),
        ManualRule(pdf_from=4, pdf_to=4, first_printed=None),
    ]
    result = result_map(pages, manual_rules=rules)
    assert [result[n].printed_page for n in (1, 2, 3)] == ["v", "vi", "vii"]
    assert result[4].printed_page is None
    assert result[4].confidence is Confidence.MANUAL
    assert result[5].printed_page == "8"


def test_load_manual_rules_from_json(tmp_path):
    path = tmp_path / "ajuste.json"
    path.write_text(
        json.dumps({"rules": [{"pdf_from": 36, "pdf_to": 36, "first_printed": "39", "note": "Primera parte"}]}),
        encoding="utf-8",
    )
    assert load_manual_rules(path) == [ManualRule(pdf_from=36, pdf_to=36, first_printed="39", note="Primera parte")]


def test_load_manual_rules_rejects_bad_ranges(tmp_path):
    path = tmp_path / "ajuste.json"
    path.write_text(json.dumps({"rules": [{"pdf_from": 10, "pdf_to": 5, "first_printed": "3"}]}), encoding="utf-8")
    with pytest.raises(ValueError):
        load_manual_rules(path)
