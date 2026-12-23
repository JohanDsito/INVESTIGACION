"""Aplicación FastAPI (Paso API, CLAUDE.md §15).

``create_app(settings)`` arma la aplicación; ``api.web.main:app`` es la instancia que sirve
uvicorn, con la configuración del entorno.

- Sin documentación interactiva (``/docs``, ``/openapi.json``) salvo con ``API_DOCS=1``.
- Todas las respuestas llevan ``Cache-Control: no-store``: pueden contener texto con derechos de
  autor y no deben quedar guardadas en cachés intermedias ni del navegador.
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request

from api import __version__

from . import health
from .database import Database
from .errors import install_error_handlers
from .settings import Settings, load_settings


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    database = Database(settings)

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
    install_error_handlers(app)

    @app.middleware("http")
    async def no_store(request: Request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    app.include_router(health.router)
    return app
