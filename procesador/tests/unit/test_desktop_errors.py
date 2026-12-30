"""Sin consola, ningún error se pierde: se ve en la ventana con un mensaje entendible y queda en el
registro local (CLAUDE.md §20, tarea 5)."""

import io
import sys

import pytest

from processor.desktop import entry
from processor.send import SendLog


def test_missing_streams_are_replaced(monkeypatch):
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    entry.ensure_streams()
    print("no se cae")  # en un programa sin consola, print sin esto lanzaba AttributeError
    sys.stderr.write("tampoco\n")


def test_streams_that_exist_are_kept(monkeypatch):
    out = io.StringIO()
    monkeypatch.setattr(sys, "stdout", out)
    entry.ensure_streams()
    assert sys.stdout is out


def test_startup_crash_is_shown_and_logged(monkeypatch, tmp_path):
    shown = []
    monkeypatch.setattr(entry, "default_base_dir", lambda: tmp_path)
    monkeypatch.setattr(entry, "show_fatal", lambda title, text: shown.append((title, text)))

    def broken_window(base, args):
        raise RuntimeError("detalle interno con /rutas/privadas")

    monkeypatch.setattr(entry, "open_window", broken_window)
    assert entry.main([]) == 1
    assert shown and "no pudo abrirse" in shown[0][1] and "RuntimeError" in shown[0][1]
    assert "detalle interno" not in shown[0][1]
    log = (tmp_path / "registro" / "envios.log").read_text(encoding="utf-8")
    assert "error_programa" in log and "etapa=inicio" in log and "tipo_error=RuntimeError" in log
    assert "detalle interno" not in log


def test_second_window_is_not_opened(monkeypatch, tmp_path):
    shown = []
    monkeypatch.setattr(entry, "default_base_dir", lambda: tmp_path)
    monkeypatch.setattr(entry, "show_fatal", lambda title, text: shown.append(text))
    monkeypatch.setattr(entry, "acquire_single_instance", lambda name: None)
    monkeypatch.setattr(entry, "open_window", lambda base, args: pytest.fail("no debía abrirse"))
    assert entry.main([]) == 0
    assert shown == ["El programa ya está abierto. Búscalo en la barra de tareas."]


@pytest.mark.skipif(sys.platform != "win32", reason="mutex de Windows")
def test_single_instance_mutex():
    first = entry.acquire_single_instance("EnviarAMiBiblioteca-prueba-unica")
    assert first is not None
    assert entry.acquire_single_instance("EnviarAMiBiblioteca-prueba-unica") is None
    entry.release_single_instance(first)
    again = entry.acquire_single_instance("EnviarAMiBiblioteca-prueba-unica")
    assert again is not None
    entry.release_single_instance(again)


def test_log_accepts_the_new_fields(tmp_path):
    log = SendLog(tmp_path / "envios.log")
    log.write("comprobacion", estado="ok", tesseract="incluido", segundos=1.2)
    log.write("error_programa", etapa="ventana", tipo_error="ValueError")


def test_the_window_asks_windows_for_its_real_scale_before_it_exists(monkeypatch, tmp_path):
    # Sin esto, con la escala de Windows al 125 % o 150 % el texto se ve borroso (CLAUDE.md §20, tarea 6).
    import tkinter

    from processor.desktop import screen

    order = []
    monkeypatch.setattr(screen, "enable_dpi_awareness", lambda *a: order.append("escala") or True)

    def fake_tk(*a, **kw):
        order.append("ventana")
        raise RuntimeError("alto aquí")

    monkeypatch.setattr(tkinter, "Tk", fake_tk)
    with pytest.raises(RuntimeError, match="alto aquí"):
        entry.open_window(tmp_path, entry._parse([]))
    assert order == ["escala", "ventana"]
