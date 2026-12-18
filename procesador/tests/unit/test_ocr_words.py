"""Tarea 3 (unitarias): convertir la salida de image_to_data de Tesseract en líneas y palabras."""

from processor.ocr import words_to_page

# Formato de pytesseract.image_to_data(..., output_type=Output.DICT).
# Niveles: 1 página, 2 bloque, 3 párrafo, 4 línea, 5 palabra. conf = -1 en niveles que no son palabra.
DATA = {
    "level":     [1, 2, 3, 4, 5, 5, 4, 5, 5, 5, 5],
    "block_num": [0, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1],
    "par_num":   [0, 0, 1, 1, 1, 1, 1, 1, 1, 1, 1],
    "line_num":  [0, 0, 0, 1, 1, 1, 2, 2, 2, 2, 2],
    "word_num":  [0, 0, 0, 0, 1, 2, 0, 1, 2, 3, 4],
    "left":      [0, 100, 100, 100, 100, 180, 100, 100, 200, 300, 400],
    "top":       [0, 50, 50, 50, 50, 52, 120, 120, 121, 119, 120],
    "width":     [1000, 500, 500, 200, 60, 150, 500, 80, 90, 80, 100],
    "height":    [2000, 100, 100, 20, 20, 18, 30, 30, 28, 31, 30],
    "conf":      [-1, -1, -1, -1, 96.5, 91.0, -1, 88.0, 90.0, 12.0, 95.0],
    "text":      ["", "", "", "", "44", "RESPUESTAS", "", "Hoy", "día,", " ", "se"],
}


def test_words_keep_pixel_boxes_and_confidence():
    page, words = words_to_page(DATA, pdf_page=7, image_width=1000, image_height=2000)
    assert [w.text for w in words] == ["44", "RESPUESTAS", "Hoy", "día,", "se"]  # sin vacíos
    first = words[0]
    assert (first.left, first.top, first.width, first.height) == (100, 50, 60, 20)
    assert first.conf == 96.5
    assert (first.block, first.paragraph, first.line) == (1, 1, 1)


def test_lines_are_grouped_and_normalized():
    page, _ = words_to_page(DATA, pdf_page=7, image_width=1000, image_height=2000)
    assert page.pdf_page == 7
    assert [line.text for line in page.lines] == ["44 RESPUESTAS", "Hoy día, se"]
    header = page.lines[0]
    assert header.top == 50 / 2000
    assert header.bottom == 70 / 2000
    assert header.left == 100 / 1000
    assert header.right == 330 / 1000
    assert page.text == "44 RESPUESTAS\nHoy día, se"
    assert page.char_count == len(page.text)


def test_empty_ocr_result_gives_empty_page():
    empty = {k: v[:1] for k, v in DATA.items()}
    page, words = words_to_page(empty, pdf_page=1, image_width=1000, image_height=2000)
    assert page.text == "" and page.lines == () and words == ()
