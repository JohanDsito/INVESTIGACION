"""``python -m processor.desktop``: abre la ventana del programa del PC.

La dirección de la API es la del servicio publicado; ``PROCESSOR_API_URL`` la cambia (p. ej., para
probar contra la API en este PC). Los datos del programa van en ``%LOCALAPPDATA%\\processor``.
"""

from __future__ import annotations

import os
import tkinter as tk

from processor import __version__
from processor.desktop.app import DesktopApp
from processor.desktop.controller import Controller
from processor.desktop.pending import PendingStore
from processor.desktop.session import SessionStore
from processor.send import default_base_dir
from processor.upload import API_ENV

DEFAULT_API_URL = "https://investigacion-y1n1.onrender.com"


def main() -> None:
    base = default_base_dir()
    controller = Controller(
        base_dir=base,
        api_url=os.environ.get(API_ENV, "").strip() or DEFAULT_API_URL,
        app_version=__version__,
        sessions=SessionStore(base / "sesion.bin"),
        pending=PendingStore(base / "pendiente.json"),
    )
    root = tk.Tk()
    DesktopApp(root, controller)
    root.mainloop()


if __name__ == "__main__":
    main()
