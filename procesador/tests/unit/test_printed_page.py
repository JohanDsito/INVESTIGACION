"""Tarea 4b (unitarias): detección de la página impresa con secuencias sintéticas.

Regla del proyecto: "mejor nulo que equivocado". Un número dudoso nunca sale con confianza alta.
"""

import json

import pytest

from processor.extract import Line, PageText
from processor.printed_page import (
    LONG_NULL_RUN,
    Confidence,
    PrintedPage,
    ManualRule,
    detect_printed_pages,
    edge_candidates,
    is_short_line,
    load_manual_rules,
    long_null_runs,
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


# ---------------------------------------------------------------- falsos números (informe del MEN)
# Paso 4, tarea 7: en un informe sin números de página, los puntos de una lista ("3.", "4.") y los
# números de fila de una tabla, en la primera o la última línea del cuerpo, salían como páginas
# seguras. Un número solo cuenta si (1) está en la franja de encabezado o de pie, (2) la línea es
# corta o su texto se repite en varias páginas, y (3) al menos 3 páginas seguidas lo confirman.


def lines_page(n: int, lines: list[tuple[str, float]]) -> PageText:
    """Página con líneas (texto, top) dadas; el resto del cuerpo, sin números."""
    built = [Line(text, top=top, bottom=top + 0.012, left=0.1, right=0.9) for text, top in lines]
    text = "\n".join(line.text for line in built)
    return PageText(pdf_page=n, text=text, lines=tuple(built), char_count=len(text), width=400, height=600)


def body_with(n: int, first: str | None = None, last: str | None = None) -> PageText:
    """Página llena de texto (de 0,09 a 0,90); `first` o `last` reemplazan la primera o la última línea."""
    tops = [0.09 + i * 0.0405 for i in range(21)]
    lines = [(BODY, top) for top in tops]
    if first is not None:
        lines[0] = (first, tops[0])
    if last is not None:
        lines[-1] = (last, tops[-1])
    return lines_page(n, lines)


def test_numbered_list_items_at_the_top_of_full_pages_are_not_page_numbers():
    """Caso PDF 29–30 del MEN: una lista numerada que empieza arriba en páginas seguidas."""
    pages = [body_with(n) for n in range(1, 21)]
    for n, item in ((9, "3. Implementación, ajuste y expansión del programa de alimentación escolar"),
                    (10, "4. Formulación y puesta en marcha de la estrategia de permanencia"),
                    (11, "5. Fortalecimiento de la gestión territorial de las secretarías")):  # fmt: skip
        pages[n - 1] = body_with(n, first=item)
    result = result_map(pages)
    assert all(r.printed_page is None and r.confidence is Confidence.NONE for r in result.values())


def test_table_row_numbers_at_the_foot_are_not_page_numbers():
    """Caso PDF 95–97 del MEN: números de fila de una tabla en la última línea."""
    pages = [body_with(n) for n in range(1, 21)]
    for n, row in ((9, "13 BUENAVENTURA 18 12.869"), (10, "14 CALDAS 22 9.311"), (11, "15 TUMACO 7 4.102")):
        pages[n - 1] = body_with(n, last=row)
    result = result_map(pages)
    assert all(r.printed_page is None for r in result.values())


@pytest.mark.parametrize("footer", ["{n}", "| {n}", "{n}."])
def test_short_footer_lines_count_as_page_numbers(footer):
    pages = [page(n, footer=footer.format(n=n + 2)) for n in range(1, 11)]
    result = result_map(pages)
    assert all(result[n].printed_page == str(n + 2) for n in range(1, 11))
    assert all(r.confidence is Confidence.HIGH for r in result.values())


def test_number_next_to_a_repeated_text_counts():
    """Pie de la revista: "28 | EDICIÓN 146". El texto se repite; el 146 no forma secuencia."""
    pages = [page(n, footer=f"{n - 2} | EDICIÓN 146") for n in range(1, 11)]
    result = result_map(pages)
    assert [result[n].printed_page for n in range(3, 11)] == [str(n - 2) for n in range(3, 11)]
    assert all(result[n].confidence is Confidence.HIGH for n in range(3, 11))


def test_number_next_to_a_text_that_never_repeats_does_not_count():
    titles = ["Balance del año", "Metas cumplidas", "Recursos girados", "Cobertura rural",
              "Docentes nuevos", "Infraestructura", "Alimentación", "Transporte"]  # fmt: skip
    pages = [page(n, header=f"{titles[n - 1]} {n + 4}") for n in range(1, 9)]
    result = result_map(pages)
    assert all(r.printed_page is None for r in result.values())


def test_chapter_title_on_two_pages_counts():
    """Capítulo corto de Respuestas: su título solo aparece en el encabezado de dos páginas."""
    headers = {n: f"{n + 18} RESPUESTAS" for n in range(1, 13, 2)}
    headers |= {2: "UNA DUDA RADICAL 20", 4: "UNA DUDA RADICAL 22"}
    headers |= {n: f"OTRO CAPÍTULO {n + 18}" for n in range(6, 13, 2)}
    pages = [page(n, header=headers[n]) for n in range(1, 13)]
    result = result_map(pages)
    assert result[2].printed_page == "20" and result[2].confidence is Confidence.HIGH
    assert result[4].printed_page == "22" and result[4].confidence is Confidence.HIGH


def test_repeated_text_tolerates_ocr_errors():
    """El encabezado de El oficio sale a veces como "EL OFICIO DE JCIOLOGO": sigue siendo el mismo."""
    headers = ["EL OFICIO DE SOCIOLOGO", "EL OFICIO DE JCIOLOGO", "EL OFICIO DE SOCIOLOGO"]
    pages = [page(n, header=f"{n + 10} {headers[(n - 1) % 3]}") for n in range(1, 10)]
    result = result_map(pages)
    assert all(result[n].printed_page == str(n + 10) for n in range(1, 10))


def test_two_pages_in_a_row_are_not_enough():
    pages = [page(n) for n in range(1, 11)]
    pages[4], pages[5] = page(5, footer="12"), page(6, footer="13")
    result = result_map(pages)
    assert all(r.printed_page is None for r in result.values())


def test_three_pages_in_a_row_confirm_the_number():
    pages = [page(n) for n in range(1, 11)]
    for n in (5, 6, 7):
        pages[n - 1] = page(n, footer=str(n + 7))
    result = result_map(pages)
    assert [result[n].printed_page for n in (5, 6, 7)] == ["12", "13", "14"]
    assert all(result[n].confidence is Confidence.HIGH for n in (5, 6, 7))


def test_one_unnumbered_page_inside_the_three_is_tolerated():
    """Una página sin número (inicio de capítulo, lámina) no corta la confirmación."""
    pages = [page(n) for n in range(1, 11)]
    for n in (5, 6, 8):
        pages[n - 1] = page(n, footer=str(n + 7))
    result = result_map(pages)
    assert [result[n].printed_page for n in (5, 6, 8)] == ["12", "13", "15"]
    assert result[7].printed_page == "14" and result[7].confidence is Confidence.INFERRED


def test_numbers_in_the_body_never_count_even_in_sequence():
    """Página que empieza a mitad de altura (p. ej., inicio de capítulo): la línea superior no es
    encabezado si está en el cuerpo."""
    pages = []
    for n in range(1, 11):
        lines = [(str(n + 3), 0.45)] + [(BODY, 0.5 + i * 0.05) for i in range(6)]
        pages.append(lines_page(n, lines))
    result = result_map(pages)
    assert all(r.printed_page is None for r in result.values())


def test_inferred_page_still_points_to_its_number_line_for_the_cleaning():
    """Caso PDF 77 de Respuestas: el encabezado ("F ESP ESTAS 86", título dañado por el OCR) no se
    repite, así que su número no cuenta; la página queda inferida por las vecinas. Pero la línea
    tiene justo ese número: se marca como línea del número para que la limpieza la quite."""
    pages = book({n: 9 for n in range(1, 21)}, 20)
    pages[9] = page(10, header="F ESP ESTAS 19")
    result = result_map(pages)
    assert result[10].printed_page == "19"
    assert result[10].confidence is Confidence.INFERRED
    assert result[10].source_line == 0  # la limpieza la quita del texto de los fragmentos
    assert result[10].raw is None  # no se muestra como lectura: el número se dedujo de las vecinas
    assert result[10].needs_review is False


# ---------------------------------------------------------------- números con adorno (arreglo A)


@pytest.mark.parametrize("line", ["-49-", "- 49 -", "—49—", "— 49 —", "[49]", "(49)", "-49", "49-"])
def test_edge_candidates_read_a_number_between_dashes_or_brackets(line):
    """Caso Biblioteca hispano americana (Google Books): "-49-"; el OCR a veces pierde un guion."""
    matches = [c for c in edge_candidates(line) if c.style == "arabic" and c.value == 49]
    assert matches and matches[0].clean and matches[0].raw == "49"
    assert is_short_line(line, "49")


def test_edge_candidates_read_a_roman_number_between_dashes():
    assert {c.value for c in edge_candidates("— xii —") if c.style == "roman"} == {12}


@pytest.mark.parametrize("decorated", ["-{n}-", "- {n} -", "[{n}]", "— {n} —"])
def test_decorated_page_numbers_count(decorated):
    pages = [page(n, header=decorated.format(n=n - 51)) for n in range(60, 80)]
    result = result_map(pages)
    assert all(result[n].printed_page == str(n - 51) for n in range(60, 80))
    assert all(r.confidence is Confidence.HIGH for r in result.values())


def test_a_citation_in_brackets_inside_the_body_is_not_a_page_number():
    """Una llamada a nota o cita "[49]" en el cuerpo, sola en su línea o dentro de una frase."""
    pages = []
    for n in range(1, 11):
        lines = [(BODY, 0.1 + i * 0.07) for i in range(12)]
        lines[5] = (f"[{n + 40}]", lines[5][1])  # sola en su línea, a mitad de página
        lines[8] = (f"como se explica en la obra citada [{n + 40}]", lines[8][1])
        pages.append(lines_page(n, lines))
    result = result_map(pages)
    assert all(r.printed_page is None for r in result.values())


def test_a_citation_in_brackets_at_the_end_of_a_footer_line_is_not_a_page_number():
    """En la franja del pie, una línea de texto que termina en "[49]" no es una línea de número."""
    pages = [page(n, footer=f"nota {n}: véase la referencia citada en el capítulo [{n + 40}]") for n in range(1, 11)]
    result = result_map(pages)
    assert all(r.printed_page is None for r in result.values())


# ---------------------------------------------------------------- encabezado con trozo repetido (arreglo B)


TOPICS = ["RELIGIOUS ORIGIN OF THE DRAMA", "MINGO REVULGO", "RODRIGO COTA", "THE CELESTINA",
          "BALLADS OF CHIVALRY", "POEM OF THE CID", "DON JUAN MANUEL", "FERNAN PEREZ DE GUZMAN",
          "MENDOZA'S GUERRA", "JUAN DE MENA", "THE MARQUIS OF SANTILLANA", "GARCI SANCHEZ"]  # fmt: skip


def test_a_header_whose_title_changes_counts_if_its_start_or_end_repeats():
    """Caso History of Spanish Literature: el título cambia en cada página, pero los pares terminan
    en "[PERIOD I." y los impares empiezan por "CHAP. XIII.]"."""
    pages = []
    for i, n in enumerate(range(20, 32)):
        printed = n - 28 + 300
        topic = TOPICS[i]
        header = f"{printed} {topic}. [PERIOD I." if printed % 2 == 0 else f"CHAP. XIII.] {topic}. {printed}"
        pages.append(page(n, header=header))
    result = result_map(pages)
    assert all(result[n].printed_page == str(n - 28 + 300) for n in range(20, 32))
    assert all(r.confidence is Confidence.HIGH for r in result.values())


def test_a_repeated_piece_on_only_two_pages_does_not_count():
    pages = [page(n, header=f"{n + 4} {TOPICS[n - 1]} ANEXO FINAL" if n in (3, 6) else f"{n + 4} {TOPICS[n - 1]}")
             for n in range(1, 9)]  # fmt: skip
    result = result_map(pages)
    assert all(r.printed_page is None for r in result.values())


# ---------------------------------------------------------------- aviso de tramos largos sin número


def _printed(n: int, value: int | None) -> PrintedPage:
    if value is None:
        return PrintedPage(n, None, None, None, Confidence.NONE, True, None)
    return PrintedPage(n, str(value), value, "arabic", Confidence.HIGH, False, 0, str(value))


def test_long_null_runs_lists_only_runs_of_the_threshold_or_more():
    """Caso Biblioteca hispano americana (dos tomos): 494 páginas nulas seguidas entre los dos."""
    pages = [_printed(n, None if n <= 10 or 41 <= n <= 70 or 100 <= n <= 129 else n) for n in range(1, 140)]
    assert long_null_runs(pages, min_len=30) == [(41, 70), (100, 129)]  # el tramo 1–10 (preliminares) no
    assert long_null_runs(pages, min_len=31) == []


def test_long_null_runs_default_threshold_is_30():
    pages = [_printed(n, None) for n in range(1, 30)] + [_printed(30, 30)]
    assert LONG_NULL_RUN == 30 and long_null_runs(pages) == []
    assert long_null_runs([_printed(n, None) for n in range(1, 31)]) == [(1, 30)]
