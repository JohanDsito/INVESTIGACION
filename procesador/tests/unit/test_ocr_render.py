"""Resolución del OCR (Paso 4, tarea 7; decisión del 27 dic. 2026).

Si la página es una sola imagen que la cubre, se renderiza a la resolución propia de la imagen cuando
es menor que la configurada: aumentarla empeoraba el OCR de un escaneo con ruido (200 ppp: 3 de 4
líneas de control a 200 ppp, 0 de 4 a 300). Nunca se sube por encima de la configurada: a 600 ppp el
OCR era 1,6 veces más lento sin ganar nada (History of Spanish Literature, medido).
"""

import pypdfium2 as pdfium
import pytest
from PIL import Image

from processor.ocr import render_dpi

LETTER = (612.0, 792.0)  # puntos


def make_pdf(path, images: list[tuple[tuple[int, int], tuple[float, float, float, float]]]):
    """images: ((ancho px, alto px), (x, y, ancho pt, alto pt)) por imagen, en una página carta."""
    pdf = pdfium.PdfDocument.new()
    page = pdf.new_page(*LETTER)
    for (w, h), (x, y, wp, hp) in images:
        image = pdfium.PdfImage.new(pdf)
        image.set_bitmap(pdfium.PdfBitmap.from_pil(Image.new("RGB", (w, h), "white")))
        image.set_matrix(pdfium.PdfMatrix().scale(wp, hp).translate(x, y))
        page.insert_obj(image)
    page.gen_content()
    pdf.save(str(path))
    pdf.close()
    return path


def dpi_of(path, configured=300):
    pdf = pdfium.PdfDocument(str(path))
    try:
        return render_dpi(pdf[0], configured)
    finally:
        pdf.close()


def test_a_full_page_image_below_the_configured_resolution_is_rendered_at_its_own(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", [((1700, 2200), (0, 0, *LETTER))])  # 200 ppp
    assert dpi_of(path) == 200


def test_a_full_page_image_above_the_configured_resolution_is_not_upscaled(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", [((5100, 6600), (0, 0, *LETTER))])  # 600 ppp
    assert dpi_of(path) == 300


def test_the_lower_of_the_two_axes_counts(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", [((2550, 2200), (0, 0, *LETTER))])  # 300 × 200 ppp
    assert dpi_of(path) == 200


@pytest.mark.parametrize(
    "images",
    [
        [((850, 1100), (0, 396, 612, 396))],  # media página
        [((1700, 1100), (0, 0, 612, 396)), ((1700, 1100), (0, 396, 612, 396))],  # dos imágenes
        [],  # sin imágenes
    ],
)
def test_other_pages_use_the_configured_resolution(tmp_path, images):
    assert dpi_of(make_pdf(tmp_path / "a.pdf", images)) == 300
