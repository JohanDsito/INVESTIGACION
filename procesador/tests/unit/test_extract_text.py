"""Paso 4, tarea 7: el texto de la página se arma carácter por carácter, alineado con los índices de PDFium.

Caso real (*Investigación en educación*, Restrepo, PDF 3): dos comillas guardadas con su código de
Windows-1252 (U+0093 y U+0094). PDFium las cuenta como caracteres, pero las deja fuera de su texto,
así que el texto y las cajas de los caracteres dejaban de coincidir. La comprobación de seguridad no
se debilita: las dos lecturas de PDFium deben coincidir, y la única diferencia admitida es un carácter
de 0x80–0x9F que PDFium dejó fuera.
"""

import pytest

from processor.extract import PageExtractionError, assemble_text, c1_to_visible


def codes(text: str) -> list[int]:
    return [ord(ch) for ch in text]


@pytest.mark.parametrize(
    "code, visible",
    [(0x93, "“"), (0x94, "”"), (0x91, "‘"), (0x92, "’"), (0x96, "–"), (0x97, "—"), (0x80, "€"), (0x85, "…")],
)
def test_windows_1252_codes_become_the_visible_character(code, visible):
    assert c1_to_visible(code) == visible


@pytest.mark.parametrize("code", [0x81, 0x8D, 0x8F, 0x90, 0x9D])
def test_codes_without_a_windows_1252_character_are_kept(code):
    assert c1_to_visible(code) == chr(code)


@pytest.mark.parametrize("ch", ["a", "ñ", "“", "\r", "\n", " ", "€"])
def test_other_characters_do_not_change(ch):
    assert c1_to_visible(ord(ch)) == ch


def test_same_text_in_both_readings():
    assert assemble_text(codes("la educación"), "la educación", excluded=set()) == "la educación"


def test_c1_characters_left_out_by_pdfium_are_restored():
    by_char = codes("el \x93campo\x94 escolar")
    reference = "el campo escolar"  # lo que devuelve PDFium: sin las dos comillas
    text = assemble_text(by_char, reference, excluded={3, 9})
    assert text == "el “campo” escolar"
    assert len(text) == len(by_char)  # siempre alineado con los índices de los caracteres


def test_line_break_hyphen_is_written_as_pdfium_writes_it():
    """Carácter a carácter, PDFium da 0x02 para el guion de corte; en su texto, U+FFFE (la limpieza lo usa)."""
    by_char = codes("infor\x02\r\nmación")
    assert assemble_text(by_char, "infor\ufffe\r\nmación", excluded=set()) == "infor\ufffe\r\nmación"


def test_c1_characters_kept_by_pdfium_are_converted_too():
    assert assemble_text(codes("\x93hola\x94"), "\x93hola\x94", excluded=set()) == "“hola”"


def test_a_left_out_character_that_is_not_c1_is_an_error():
    with pytest.raises(PageExtractionError):
        assemble_text(codes("abc"), "ac", excluded={1})


def test_different_content_is_an_error():
    with pytest.raises(PageExtractionError):
        assemble_text(codes("campo"), "camp0", excluded=set())


def test_inserted_characters_are_an_error():
    with pytest.raises(PageExtractionError):
        assemble_text(codes("campo"), "campos", excluded=set())


def test_missing_characters_not_declared_as_left_out_are_an_error():
    with pytest.raises(PageExtractionError):
        assemble_text(codes("el \x93campo"), "el campo", excluded=set())


def test_the_error_message_is_in_spanish_and_has_no_document_text():
    with pytest.raises(PageExtractionError) as info:
        assemble_text(codes("texto secreto"), "texto secretx", excluded=set(), pdf_page=7)
    message = str(info.value)
    assert message.startswith("Página 7:")
    assert "secret" not in message
