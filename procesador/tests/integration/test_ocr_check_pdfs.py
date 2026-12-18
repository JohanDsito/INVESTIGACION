"""Tarea 2 (integración): clasificación de páginas en los PDF de prueba."""

import pytest

from processor.extract import iter_pages
from processor.ocr_check import TextLayerStatus, check_page

pytestmark = pytest.mark.fixtures_required


def classify(path):
    return {p.pdf_page: check_page(p) for p in iter_pages(path)}


def test_respuestas_only_textless_front_pages_need_ocr(respuestas_pdf):
    result = classify(respuestas_pdf)
    need = sorted(n for n, r in result.items() if r.needs_ocr)
    assert need == [1, 2, 3, 5, 6, 7]
    assert all(r.status is TextLayerStatus.TEXT for n, r in result.items() if n not in need)


def test_oficio_keeps_abbyy_layer_only_empty_pages_need_ocr(oficio_pdf):
    result = classify(oficio_pdf)
    need = sorted(n for n, r in result.items() if r.needs_ocr)
    assert need == [27, 83, 99, 129, 205, 327, 345, 351]
    assert all(r.visible_chars == 0 for n, r in result.items() if n in need)


def test_image_only_pdf_needs_ocr_on_every_page(image_only_pdf):
    result = classify(image_only_pdf)
    assert len(result) == 3
    assert all(r.status is TextLayerStatus.NO_TEXT for r in result.values())
