"""Líneas con tinta que el OCR no leyó (Paso 4, tarea 7; señal aprobada el 27 dic. 2026).

Tesseract puede saltarse líneas enteras de un escaneo con ruido sin dar ninguna palabra, así que la
confianza no lo delata. La señal: después de tapar las cajas de las palabras reconocidas, ¿queda tinta
en una franja del alto de una línea y con buena parte del ancho de la página?
"""

import random

from PIL import Image, ImageDraw

from processor.ocr import OcrWord, unread_ink_lines

W, H = 1000, 1400
LINE_H = 20


def word(left, top, width, height=LINE_H):
    return OcrWord("palabra", 90.0, left, top, width, height, 1, 1, 1)


def page_with_lines(tops, noise=0.0, seed=1):
    img = Image.new("L", (W, H), 255)
    draw = ImageDraw.Draw(img)
    for top in tops:  # una "línea de texto": trazos negros separados, del 10 % al 90 % del ancho
        for x in range(100, 900, 30):
            draw.rectangle([x, top, x + 20, top + LINE_H], fill=0)
    if noise:
        rnd = random.Random(seed)
        for _ in range(int(W * H * noise)):
            img.putpixel((rnd.randrange(W), rnd.randrange(H)), 0)
    return img


def covering(tops):
    return [word(100, top, 800) for top in tops]


def test_a_line_without_words_is_reported_with_its_position():
    img = page_with_lines([100, 200, 300])
    lines = unread_ink_lines(img, covering([100, 300]))
    assert len(lines) == 1
    top, bottom = lines[0]
    assert top <= 220 / H and bottom >= 200 / H and bottom - top < 60 / H


def test_lines_covered_by_words_are_not_reported():
    img = page_with_lines([100, 200, 300])
    assert unread_ink_lines(img, covering([100, 200, 300])) == ()


def test_speckle_noise_is_not_a_line():
    img = page_with_lines([100, 300], noise=0.02)
    assert unread_ink_lines(img, covering([100, 300])) == ()


def test_a_short_ink_mark_is_not_a_line():
    """Un número de página o un adorno pequeño sin palabra no es una línea perdida (< 15 % del ancho)."""
    img = page_with_lines([100])
    ImageDraw.Draw(img).rectangle([480, 1300, 520, 1320], fill=0)
    assert unread_ink_lines(img, covering([100])) == ()


def test_a_blank_page_has_no_unread_lines():
    assert unread_ink_lines(Image.new("L", (W, H), 255), []) == ()


def test_a_page_with_ink_and_no_words_reports_every_line():
    img = page_with_lines([100, 300, 500])
    assert len(unread_ink_lines(img, [])) == 3
