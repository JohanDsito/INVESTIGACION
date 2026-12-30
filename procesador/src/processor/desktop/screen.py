"""Cuentas de pantalla de la ventana (CLAUDE.md §20, tarea 6): altura máxima, posición y escala de Windows.

- La ventana se abre como mucho de la altura útil de la pantalla (sin la barra de tareas), descontando el
  marco, la barra de título y el menú. En una pantalla de 1072×537 la ventana de 557 px dejaba fuera
  «Enviar», el avance y el resultado (visto en Windows Sandbox el 29 dic. 2026).
- El proceso se declara «DPI aware» antes de crear la ventana: así Windows no estira una imagen de 96 ppp
  (texto borroso con la escala al 125 % o 150 %) y Tk dibuja las letras a su tamaño real. Se usa el modo
  «system aware»: Tk 8.6 no sabe cambiar de escala al pasar la ventana a otro monitor.
- Las medidas en píxeles de la ventana (márgenes, ancho del texto) se multiplican por ``ui_scale``.
"""

from __future__ import annotations

import ctypes
import sys

MIN_HEIGHT = 300  # por debajo, ni la franja fija con su mensaje cabe: se deja así y la ventana se puede mover
PROCESS_SYSTEM_DPI_AWARE = 1
SPI_GETWORKAREA = 0x0030
SM_CYCAPTION, SM_CYMENU, SM_CYSIZEFRAME, SM_CXPADDEDBORDER = 4, 15, 33, 92


def fitted_height(natural: int, *, work_height: int, chrome: int) -> int:
    """La altura del contenido: la natural si cabe; si no, la útil menos el marco (nunca menos de MIN_HEIGHT)."""
    return min(natural, max(MIN_HEIGHT, work_height - chrome))


def placement(width: int, height: int, *, chrome: int, work: tuple[int, int, int, int]) -> tuple[int, int]:
    """Esquina de la ventana dentro del área útil ``(izq, arriba, der, abajo)``: centrada, sin salirse."""
    left, top, right, bottom = work
    x = left + max(0, (right - left - width) // 2)
    y = top + max(0, (bottom - top - height - chrome) // 2)
    return x, y


def ui_scale(pixels_per_inch: float) -> float:
    """Escala de Windows (96 ppp = 100 %)."""
    return round(pixels_per_inch / 96, 2) if pixels_per_inch and pixels_per_inch > 0 else 1.0


def _windll():
    return getattr(ctypes, "windll", None) if sys.platform == "win32" else None


def enable_dpi_awareness(windll=..., /) -> bool:
    """Pide a Windows dibujar la ventana a su resolución real. Va antes de crear la ventana de Tk."""
    windll = _windll() if windll is ... else windll
    if windll is None:
        return False
    try:
        windll.shcore.SetProcessDpiAwareness(PROCESS_SYSTEM_DPI_AWARE)
        return True
    except (AttributeError, OSError):
        pass
    try:
        return bool(windll.user32.SetProcessDPIAware())  # Windows antiguos
    except (AttributeError, OSError):
        return False


def work_area() -> tuple[int, int, int, int] | None:
    """El área útil de la pantalla principal (sin la barra de tareas), en píxeles reales; None fuera de Windows."""
    windll = _windll()
    if windll is None:
        return None
    from ctypes import wintypes

    rect = wintypes.RECT()
    if not windll.user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(rect), 0):
        return None
    return rect.left, rect.top, rect.right, rect.bottom


def window_chrome(_root=None) -> int:
    """Alto del marco, la barra de título y el menú de una ventana normal; 60 si no se puede saber."""
    windll = _windll()
    if windll is None:
        return 60
    metric = windll.user32.GetSystemMetrics
    frame = metric(SM_CYSIZEFRAME) + metric(SM_CXPADDEDBORDER)
    return metric(SM_CYCAPTION) + metric(SM_CYMENU) + 2 * frame
