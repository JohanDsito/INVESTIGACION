"""Tarea 5 (unitarias): limpieza de encabezados/pies, guiones de corte y espacios."""

from processor.cleaning import clean_pages, header_signature
from processor.extract import Line, PageText
from processor.printed_page import Confidence, PrintedPage


def mkpage(n: int, lines: list[str]) -> PageText:
    ls = tuple(
        Line(t, top=0.05 + i * 0.05, bottom=0.07 + i * 0.05, left=0.1, right=0.9) for i, t in enumerate(lines)
    )
    text = "\n".join(t for t in lines)
    return PageText(pdf_page=n, text=text, lines=ls, char_count=len(text), width=400, height=600)


def printed(n: int, value: int | None, source_line: int | None = None) -> PrintedPage:
    if value is None:
        return PrintedPage(n, None, None, None, Confidence.NONE, True, None)
    conf = Confidence.HIGH if source_line is not None else Confidence.INFERRED
    return PrintedPage(n, str(value), value, "arabic", conf, False, source_line)


def texts(clean_page):
    return [line.text for line in clean_page.lines]


# ---------------------------------------------------------------- encabezados


def running_book(n_pages: int = 6):
    pages, info = [], []
    for n in range(1, n_pages + 1):
        p = n + 40
        header = f"{p} RESPUESTAS" if p % 2 == 0 else f"LA SOCIOLOGÍA COMO SOCIOANÁLISIS {p}"
        pages.append(mkpage(n, [header, f"cuerpo de la página {n}, primera línea.", "segunda línea del cuerpo."]))
        info.append(printed(n, p, source_line=0))
    return pages, info


def test_detected_header_line_is_removed_and_raw_page_kept():
    pages, info = running_book()
    cleaned = clean_pages(pages, info)
    assert texts(cleaned[0]) == ["cuerpo de la página 1, primera línea.", "segunda línea del cuerpo."]
    assert cleaned[0].removed == ((0, "page_number_line"),)
    assert pages[1].lines[0].text == "42 RESPUESTAS"  # el texto original no se modifica


def test_page_number_line_of_inferred_page_is_removed():
    """Página inferida porque hubo que corregir caracteres ('13 O'): su línea de número también se quita."""
    pages, info = running_book()
    pages[2] = mkpage(3, ["13 O RESPUESTAS", "texto de la página tres."])
    info[2] = PrintedPage(3, "130", 130, "arabic", Confidence.INFERRED, False, 0, "13 O")
    cleaned = clean_pages(pages, info)
    assert texts(cleaned[2]) == ["texto de la página tres."]
    assert cleaned[2].removed == ((0, "page_number_line"),)


def test_running_header_on_inferred_page_is_removed():
    pages, info = running_book()
    pages[2] = mkpage(3, ["19 RESPUESTAS", "texto de la página tres.", "fin."])  # número mal leído
    info[2] = printed(3, 43)  # inferida, sin línea de origen
    cleaned = clean_pages(pages, info)
    assert texts(cleaned[2]) == ["texto de la página tres.", "fin."]
    assert cleaned[2].removed == ((0, "running_header"),)


def test_noisy_variant_of_running_header_is_removed():
    pages, info = running_book(8)  # 3 copias limpias del encabezado impar, además de la variante
    pages[4] = mkpage(5, ["LA SOCIOLOGÍA COMO SOCIOANALIS1S 45", "texto.", "más texto."])
    info[4] = printed(5, 45)
    cleaned = clean_pages(pages, info)
    assert texts(cleaned[4]) == ["texto.", "más texto."]


def test_bare_number_and_split_header_are_removed():
    """Caso PDF 208 de El oficio: '22 7' arriba y el título del encabezado en la línea siguiente."""
    pages, info = [], []
    for n in range(1, 7):
        pages.append(mkpage(n, [f"LA CONSTRUCCIÓN DEL OBJETO {n + 200}", "cuerpo.", "más cuerpo."]))
        info.append(printed(n, n + 200, source_line=0))
    pages[3] = mkpage(4, ["22 7", "LA CONSTRUCCIÓN DEL OBJETO", "cuerpo de la cuatro.", "fin."])
    info[3] = printed(4, 204)
    cleaned = clean_pages(pages, info)
    assert texts(cleaned[3]) == ["cuerpo de la cuatro.", "fin."]
    assert dict(cleaned[3].removed) == {0: "bare_number", 1: "running_header"}


def test_chapter_title_is_kept():
    pages, info = running_book()
    pages[2] = mkpage(3, ["1. La sociología como socioanálisis", "Primer párrafo del capítulo.", "43"])
    info[2] = printed(3, 43, source_line=2)  # número al pie
    cleaned = clean_pages(pages, info)
    assert texts(cleaned[2]) == ["1. La sociología como socioanálisis", "Primer párrafo del capítulo."]


def test_header_signature_ignores_digits_accents_and_punctuation():
    assert header_signature("LA SOCIOLOGÍA COMO SOCIOANÁLISIS 45") == "LA SOCIOLOGIA COMO SOCIOANALISIS"
    assert header_signature("44 RESPUESTAS") == "RESPUESTAS"
    assert header_signature("22 7") == ""


# ---------------------------------------------------------------- guiones y espacios


def test_pdfium_soft_hyphen_marker_is_removed():
    cleaned = clean_pages([mkpage(1, ["se lo em￾plea; o, por lo menos"])], [printed(1, None)])
    assert texts(cleaned[0]) == ["se lo emplea; o, por lo menos"]


def test_line_end_hyphen_joins_word():
    cleaned = clean_pages([mkpage(1, ["oponer objeto y sujeto, educa- ", "ción y causa"])], [printed(1, None)])
    assert texts(cleaned[0]) == ["oponer objeto y sujeto, educación", "y causa"]


def test_hyphen_inside_line_is_kept():
    cleaned = clean_pages([mkpage(1, ["un análisis socio-económico del campo"])], [printed(1, None)])
    assert texts(cleaned[0]) == ["un análisis socio-económico del campo"]


def test_line_end_hyphen_before_uppercase_is_kept():
    cleaned = clean_pages([mkpage(1, ["la correspondencia Marx-", "Engels muestra"])], [printed(1, None)])
    assert texts(cleaned[0]) == ["la correspondencia Marx-", "Engels muestra"]


def test_dash_is_not_treated_as_hyphen():
    cleaned = clean_pages([mkpage(1, ["el positivismo —", "preocupado por imitar"])], [printed(1, None)])
    assert texts(cleaned[0]) == ["el positivismo —", "preocupado por imitar"]


def test_hyphenation_across_pages_skips_removed_header():
    pages, info = running_book(4)
    pages[0] = mkpage(1, ["41 LA SOCIOLOGÍA", "oponer objeto y sujeto, inten-"])
    pages[1] = mkpage(2, ["42 RESPUESTAS", "ción y causa, materialidad"])
    info[0], info[1] = printed(1, 41, source_line=0), printed(2, 42, source_line=0)
    cleaned = clean_pages(pages, info)
    assert texts(cleaned[0]) == ["oponer objeto y sujeto, intención"]
    assert texts(cleaned[1]) == ["y causa, materialidad"]


def test_whole_line_consumed_by_hyphen_join_is_dropped():
    cleaned = clean_pages([mkpage(1, ["la cien-", "cia", "sigue aquí"])], [printed(1, None)])
    assert texts(cleaned[0]) == ["la ciencia", "sigue aquí"]


def test_whitespace_is_normalized_and_empty_lines_dropped():
    cleaned = clean_pages([mkpage(1, ["  hola    mundo  ", "   ", "fin"])], [printed(1, None)])
    assert texts(cleaned[0]) == ["hola mundo", "fin"]


def test_page_number_glued_after_soft_hyphen_is_stripped():
    """Caso PDF 165 de Respuestas: 'infor\\ufffe185' (185 = página impresa) al final de la página."""
    cleaned = clean_pages([mkpage(1, ["texto", "radical que mis infor￾185"])], [printed(1, 185)])
    assert texts(cleaned[0]) == ["texto", "radical que mis infor"]
    assert cleaned[0].ends_with_hyphen is True


def test_clean_lines_keep_source_index_and_geometry():
    pages, info = running_book()
    line = clean_pages(pages, info)[0].lines[0]
    assert line.source_index == 1
    assert line.top == pages[0].lines[1].top


def test_empty_page():
    cleaned = clean_pages([mkpage(1, [])], [printed(1, None)])
    assert cleaned[0].lines == () and cleaned[0].text == ""
