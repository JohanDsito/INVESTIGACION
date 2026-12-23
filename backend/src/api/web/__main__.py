"""``python -m api.web``: arranca la API.

En este PC escucha solo en 127.0.0.1. En Render: ``python -m api.web --host 0.0.0.0 --puerto $PORT``
(Render da el puerto en la variable ``PORT``).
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
    parser.add_argument("--host", default="127.0.0.1",
                        help="dirección en la que escucha (127.0.0.1 por defecto: solo este PC; 0.0.0.0 en Render)")
    args = parser.parse_args(argv)
    # Sin el registro de acceso de uvicorn: lleva la consulta de la URL (las búsquedas).
    # La API registra su propio acceso, sin la consulta (api.web.access).
    uvicorn.run("api.web.main:app", host=args.host, port=args.puerto, access_log=False, log_config=LOG_CONFIG)


if __name__ == "__main__":
    main()
