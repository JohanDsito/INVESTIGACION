"""Tarea 2 (unitarias): ¿la página necesita OCR?"""

from processor.extract import Line, PageText
from processor.ocr_check import TextLayerStatus, check_page


def make_page(text: str) -> PageText:
    lines = tuple(
        Line(text=t, top=i / 50, bottom=i / 50 + 0.01, left=0.1, right=0.9)
        for i, t in enumerate(text.split("\n"))
        if t.strip()
    )
    return PageText(
        pdf_page=1,
        text="\n".join(line.text for line in lines),
        lines=lines,
        char_count=len(text),
        width=400,
        height=600,
    )


SPANISH = (
    "La objetivación participante que, sin duda alguna, representa la cumbre del\n"
    "arte sociológico, sólo puede alcanzarse si descansa en una objetivación lo más\n"
    "completa posible del interés por objetivar."
)


def test_empty_page_has_no_text():
    result = check_page(make_page(""))
    assert result.status is TextLayerStatus.NO_TEXT
    assert result.needs_ocr
    assert result.visible_chars == 0
    assert result.word_ratio is None


def test_few_characters_count_as_no_text():
    assert check_page(make_page("12 ·")).status is TextLayerStatus.NO_TEXT


def test_normal_spanish_text():
    result = check_page(make_page(SPANISH))
    assert result.status is TextLayerStatus.TEXT
    assert not result.needs_ocr
    assert result.word_ratio > 0.9


def test_index_page_with_numbers_is_not_low_quality():
    index = "ÍNDICE 7\n1.5. LA TENTACIÓN DEL PROFETISMO 196\nTeoría y experimentación 283\n17. M. Weber, 196; 18. B. M. Berger, 198"
    assert check_page(make_page(index)).status is TextLayerStatus.TEXT


def test_garbage_text_is_low_quality_but_not_sent_to_ocr():
    garbage = "x#q@ ~~%& ]]|| §§¬¬ 0x7f@@ ~~~ ##$$ ^^^^ ||| }}{{ \\\\ ¤¤¤ @#@# ~|~ ##"
    result = check_page(make_page(garbage))
    assert result.status is TextLayerStatus.LOW_QUALITY
    assert not result.needs_ocr  # solo se informa; no se re-procesa


def test_thresholds_are_configurable():
    page = make_page("Hola mundo")
    assert check_page(page, min_chars=100).status is TextLayerStatus.NO_TEXT
    assert check_page(page, min_chars=5).status is TextLayerStatus.TEXT
