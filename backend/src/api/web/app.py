"""Aplicación FastAPI (Paso API, CLAUDE.md §15).

``create_app(settings)`` arma la aplicación; ``api.web.main:app`` es la instancia que sirve
uvicorn, con la configuración del entorno.

- Sin documentación interactiva (``/docs``, ``/openapi.json``) salvo con ``API_DOCS=1``.
- Todas las respuestas llevan ``Cache-Control: no-store``: pueden contener texto con derechos de
  autor y no deben quedar guardadas en cachés intermedias ni del navegador.
- Registro de acceso propio (``api.web.access``): método, ruta **sin la consulta**, código y
  milisegundos. Las búsquedas van en la consulta (``/search?q=…``) y pueden ser frases copiadas de
  un libro: no se registran. El registro de acceso de uvicorn se apaga al arrancar.
- ``Server-Timing: app;dur=…`` en cada respuesta: milisegundos dentro del servidor (consultas a
  la base incluidas), para separarlos de la red al medir (tarea 4).
"""

from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request

from api import __version__
from api.storage import ObjectStore, make_store

from . import auth, evidences, health, library, uploads
from .database import Database
from .errors import install_error_handlers
from .settings import Settings, load_settings


access_log = logging.getLogger("api.web.access")


_FROM_SETTINGS = object()


def create_app(settings: Settings | None = None, store: ObjectStore | None | object = _FROM_SETTINGS) -> FastAPI:
    """``store``: almacén de archivos; por defecto, el de la configuración (o ninguno)."""
    settings = settings or load_settings()
    database = Database(settings)
    if store is _FROM_SETTINGS:
        store = make_store(settings.storage)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        database.open()
        try:
            yield
        finally:
            database.close()

    app = FastAPI(
        title="API del sistema de apoyo a la investigación",
        version=__version__,
        docs_url="/docs" if settings.docs else None,
        redoc_url=None,
        openapi_url="/openapi.json" if settings.docs else None,
        lifespan=lifespan,
    )
    app.state.database = database
    app.state.settings = settings
    app.state.store = store
    install_error_handlers(app)

    @app.middleware("http")
    async def no_store_and_log(request: Request, call_next):
        start = time.perf_counter()
        response = await call_next(request)
        ms = (time.perf_counter() - start) * 1000
        response.headers["Cache-Control"] = "no-store"
        response.headers["Server-Timing"] = f"app;dur={ms:.1f}"  # tiempo del servidor, sin la red
        access_log.info("%s %s %s %.0f ms", request.method, request.url.path, response.status_code, ms)
        return response

    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(library.router)
    app.include_router(uploads.router)
    app.include_router(evidences.router)
    return app
