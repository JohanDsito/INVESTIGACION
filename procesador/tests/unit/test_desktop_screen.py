"""Cuentas de pantalla de la ventana del PC (CLAUDE.md §20, tarea 6): altura máxima, posición y escala.

Caso real (Sandbox, 29 dic. 2026): pantalla de 1072×537 con la barra de tareas; la ventana medía 557 px y
el botón «Enviar», el avance y el resultado quedaban fuera de la vista.
"""

from types import SimpleNamespace

from processor.desktop import screen


def test_the_window_keeps_its_natural_height_when_it_fits():
    assert screen.fitted_height(500, work_height=1000, chrome=60) == 500


def test_the_window_never_grows_past_the_usable_height():
    # 537 de pantalla − 48 de barra de tareas = 489 útiles; menos el marco, el título y el menú.
    assert screen.fitted_height(557, work_height=489, chrome=60) == 429


def test_a_tiny_screen_still_gets_a_usable_minimum():
    assert screen.fitted_height(557, work_height=200, chrome=60) == screen.MIN_HEIGHT


def test_the_window_is_placed_inside_the_work_area():
    # Área útil de 1072×489 empezando arriba a la izquierda; ventana de 576×429 con 60 de marco.
    x, y = screen.placement(576, 429, chrome=60, work=(0, 0, 1072, 489))
    assert x == (1072 - 576) // 2 and y == 0
    x, y = screen.placement(500, 300, chrome=60, work=(100, 40, 1380, 760))
    assert 100 <= x and x + 500 <= 1380 and 40 <= y and y + 300 + 60 <= 760


def test_scale_follows_the_screen_dpi():
    assert screen.ui_scale(96) == 1.0
    assert screen.ui_scale(120) == 1.25  # escala de Windows al 125 %
    assert screen.ui_scale(144) == 1.5
    assert screen.ui_scale(0) == 1.0  # dato raro: sin escala


def test_dpi_awareness_is_asked_for_before_the_window():
    calls = []
    fake = SimpleNamespace(shcore=SimpleNamespace(SetProcessDpiAwareness=lambda level: calls.append(level) or 0),
                           user32=SimpleNamespace(SetProcessDPIAware=lambda: calls.append("viejo") or 1))
    assert screen.enable_dpi_awareness(fake) is True
    assert calls == [1]  # «system aware»: Tk 8.6 no sabe cambiar de escala entre monitores


def test_dpi_awareness_falls_back_to_the_old_call():
    calls = []

    def fails(level):
        raise OSError("sin shcore")

    fake = SimpleNamespace(shcore=SimpleNamespace(SetProcessDpiAwareness=fails),
                           user32=SimpleNamespace(SetProcessDPIAware=lambda: calls.append("viejo") or 1))
    assert screen.enable_dpi_awareness(fake) is True and calls == ["viejo"]


def test_dpi_awareness_without_windows_does_nothing():
    assert screen.enable_dpi_awareness(None) is False
