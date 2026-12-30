"""Punto de entrada del programa empaquetado (PyInstaller): la ventana «Enviar a mi biblioteca»."""

import sys

from processor.desktop.entry import main

if __name__ == "__main__":
    sys.exit(main())
