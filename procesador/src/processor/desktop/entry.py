"""Arranque del programa del PC (CLAUDE.md §20, tareas 4 y 5).

- Sin opciones: abre la ventana. Una sola a la vez (mutex de Windows con nombre: el instalador también
  lo usa para pedir que se cierre antes de actualizar o desinstalar).
- ``--comprobar``: «Comprobar instalación» sin ventana; deja el resultado en el registro local y
  termina con código 0 (todo bien) o 1.
- ``--cerrar-sesion``: lo usa el desinstalador. Cierra la sesión en el servidor si hay conexión y
  borra los datos del programa en este PC (sesión, envío pendiente, carpetas de trabajo y registro).

El programa instalado no tiene consola: un error al arrancar se muestra en un cuadro de Windows y
queda en el registro (solo la etapa y el tipo de error).
"""

from __future__ import annotations

import argparse
import functools
import os
import shutil
import sys
from collections.abc import Callable
from pathlib import Path

from processor import __version__
from processor.desktop import client, session
from processor.desktop.selfcheck import run_check
from processor.send import LOG_DIR, LOG_NAME, SENDS_DIR, SendLog, default_base_dir, error_cause
from processor.upload import API_ENV

DEFAULT_API_URL = "https://investigacion-y1n1.onrender.com"
APP_TITLE = "Enviar a mi biblioteca"
APP_MUTEX = "EnviarAMiBiblioteca-programa"  # el mismo nombre va en el instalador (AppMutex)
FORGET_TIMEOUT = 20  # segundos para avisar al servidor al desinstalar
ERROR_ALREADY_EXISTS = 183


def ensure_streams() -> None:
    """Sin consola, ``sys.stdout`` y ``sys.stderr`` son ``None`` y cualquier escritura fallaría."""
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))  # noqa: SIM115


def show_fatal(title: str, text: str) -> None:
    """Un cuadro de Windows que no depende de tkinter (por si tkinter es lo que falló)."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, text, title, 0x10 | 0x40000)  # error, al frente
    except Exception:  # noqa: BLE001 - es el último recurso
        pass


def acquire_single_instance(name: str):
    """Un identificador si esta es la única ventana abierta; ``None`` si ya hay otra."""
    if sys.platform != "win32":
        return object()
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    kernel32.CreateMutexW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
    handle = kernel32.CreateMutexW(None, False, name)
    if not handle:
        return object()  # sin mutex no se bloquea el programa
    if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        kernel32.CloseHandle(handle)
        return None
    return handle


def release_single_instance(handle) -> None:
    if sys.platform == "win32" and isinstance(handle, int):
        import ctypes

        ctypes.WinDLL("kernel32").CloseHandle(handle)


def forget_this_pc(
    base: Path,
    *,
    logout_fn: Callable[..., None] = functools.partial(client.logout, timeout=FORGET_TIMEOUT),
    unprotect: Callable[[bytes], bytes] = session.unprotect,
    app_version: str = __version__,
) -> None:
    """Para el desinstalador: revoca el token (si se puede) y borra solo los datos del programa."""
    base = Path(base)
    try:
        saved = session.SessionStore(base / "sesion.bin", unprotect=unprotect).load()
    except Exception:  # noqa: BLE001 - se borra igual
        saved = None
    if saved is not None:
        try:
            logout_fn(saved.api_url, saved.token, app_version=app_version)
        except Exception:  # noqa: BLE001 - sin conexión: el token vence solo (90 días)
            pass
    for name in ("sesion.bin", "pendiente.json"):
        try:
            (base / name).unlink(missing_ok=True)
        except OSError:
            pass
    for folder in (SENDS_DIR, LOG_DIR):
        shutil.rmtree(base / folder, ignore_errors=True)


def open_window(base: Path, args: argparse.Namespace) -> None:
    import tkinter as tk

    from processor.desktop.app import DesktopApp
    from processor.desktop.controller import Controller
    from processor.desktop.pending import PendingStore

    controller = Controller(
        base_dir=base,
        api_url=os.environ.get(API_ENV, "").strip() or DEFAULT_API_URL,
        app_version=__version__,
        sessions=session.SessionStore(base / "sesion.bin"),
        pending=PendingStore(base / "pendiente.json"),
    )
    from processor.desktop import screen

    screen.enable_dpi_awareness()  # antes de crear la ventana: texto nítido con la escala de Windows
    root = tk.Tk()
    DesktopApp(root, controller)
    root.mainloop()


def _parse(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="EnviarAMiBiblioteca", add_help=False)
    parser.add_argument("--comprobar", action="store_true")
    parser.add_argument("--cerrar-sesion", action="store_true")
    args, _unknown = parser.parse_known_args(argv)  # sin consola, una opción desconocida no debe cerrar el programa
    return args


def main(argv: list[str] | None = None) -> int:
    ensure_streams()
    args = _parse(argv)
    base = default_base_dir()
    log = SendLog(base / LOG_DIR / LOG_NAME)
    if args.cerrar_sesion:
        forget_this_pc(base)
        return 0
    if args.comprobar:
        return 0 if run_check(base, log=log).ok else 1

    handle = acquire_single_instance(APP_MUTEX)
    if handle is None:
        show_fatal(APP_TITLE, "El programa ya está abierto. Búscalo en la barra de tareas.")
        return 0
    try:
        open_window(base, args)
        return 0
    except Exception as exc:  # noqa: BLE001 - sin consola, se dice en un cuadro y se anota
        try:
            log.write("error_programa", etapa="inicio", tipo_error=type(exc).__name__, causa=error_cause(exc))
        except OSError:
            pass
        show_fatal(APP_TITLE, f"El programa no pudo abrirse (error {type(exc).__name__}). Se anotó en el registro "
                              f"del programa ({base / LOG_DIR / LOG_NAME}). Avisa al desarrollador.")  # fmt: skip
        return 1
    finally:
        release_single_instance(handle)
