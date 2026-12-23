"""``python -m api.web``: arranca la API en este PC para probarla (solo escucha en 127.0.0.1).

En Render se arranca con uvicorn directamente (tarea 4 del Paso API).
"""

from __future__ import annotations

import argparse

import uvicorn

# Registro de uvicorn + el de la API (api.web y api.web.access) a la consola, con hora.
LOG_CONFIG = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"plain": {"format": "%(asctime)s %(levelname)s %(name)s: %(message)s"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "plain"}},
    "loggers": {
        "uvicorn": {"handlers": ["console"], "level": "INFO"},
        "uvicorn.error": {"level": "INFO"},
        "api.web": {"handlers": ["console"], "level": "INFO"},
    },
}


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m api.web", description="Arranca la API en este PC.")
    parser.add_argument("--puerto", type=int, default=8000, help="puerto (8000 por defecto)")
    args = parser.parse_args(argv)
    # Sin el registro de acceso de uvicorn: lleva la consulta de la URL (las búsquedas).
    # La API registra su propio acceso, sin la consulta (api.web.access).
    uvicorn.run("api.web.main:app", host="127.0.0.1", port=args.puerto, access_log=False, log_config=LOG_CONFIG)


if __name__ == "__main__":
    main()
