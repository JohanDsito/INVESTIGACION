"""``python -m processor.desktop``: abre la ventana del programa del PC (ver ``entry``).

La dirección de la API es la del servicio publicado; ``PROCESSOR_API_URL`` la cambia (p. ej., para
probar contra la API en este PC). Los datos del programa van en ``%LOCALAPPDATA%\\processor``.
"""

import sys

from processor.desktop.entry import DEFAULT_API_URL, main

__all__ = ["DEFAULT_API_URL", "main"]

if __name__ == "__main__":
    sys.exit(main())
