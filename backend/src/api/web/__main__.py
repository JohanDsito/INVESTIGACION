"""``python -m api.web``: arranca la API en este PC para probarla (solo escucha en 127.0.0.1).

En Render se arranca con uvicorn directamente (tarea 4 del Paso API).
"""

from __future__ import annotations

import argparse

import uvicorn


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m api.web", description="Arranca la API en este PC.")
    parser.add_argument("--puerto", type=int, default=8000, help="puerto (8000 por defecto)")
    args = parser.parse_args(argv)
    uvicorn.run("api.web.main:app", host="127.0.0.1", port=args.puerto)


if __name__ == "__main__":
    main()
