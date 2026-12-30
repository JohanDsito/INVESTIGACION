"""Aplicación FastAPI (Paso API, CLAUDE.md §15).

``create_app(settings)`` arma la aplicación; ``api.web.main:app`` es la instancia que sirve
uvicorn, con la configuración del entorno.

- Sin documentación interactiva (``/docs``, ``/openapi.json``) salvo con ``API_DOCS=1``.
- Todas las respuestas llevan ``Cache-Control: no-store``: pueden contener texto con derechos de
  autor y no deben quedar guardadas en cachés intermedias ni del navegador.
- Registro de acceso propio (``api.web.access``): método, ruta **sin la consulta**, código y
  milisegundos. Las búsquedas van en la consulta (``/search?q=…``) y pueden ser frases copiadas de
  un libro: no se registran. El registro de acceso de uvicorn se apaga al arrancar.
- Si existe la interfaz compilada (``settings.frontend_dir``), ``/`` da su ``index.html`` y
  ``/assets/…`` sus archivos (con caché larga: su nombre cambia en cada compilación). Mismo
  origen que la API: CORS sigue cerrado (CLAUDE.md §16).
- Cabeceras de seguridad en todas las respuestas: CSP estricta (solo archivos propios, sin código
  en línea, sin marcos), ``nosniff``, sin ``Referer``, y HSTS cuando la petición llegó por HTTPS.
- ``/guia-programa``: guía pública del programa del PC (``api.web.guide``), con ``X-Robots-Tag``.
- ``Server-Timing: app;dur=…`` en cada respuesta: milisegundos dentro del servidor (consultas a
  la base incluidas), para separarlos de la red al medir (tarea 4).
"""

from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from api import __version__
from api.sources.web_usage import OfficialCache
from api.storage import ObjectStore, make_store

from . import auth, evidences, export, guide, health, library, sources, uploads, vocabulary
from .database import Database
from .errors import install_error_handlers
from .settings import Settings, load_settings


access_log = logging.getLogger("api.web.access")

CSP = "; ".join([
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self'",
    "img-src 'self' data:",
    "font-src 'self'",
    "connect-src 'self'",
    "object-src 'none'",
    "base-uri 'none'",
    "form-action 'self'",
    "frame-ancestors 'none'",
])  # fmt: skip
SECURITY_HEADERS = {
    "Content-Security-Policy": CSP,
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
    "Cross-Origin-Opener-Policy": "same-origin",
}
ASSET_CACHE = "public, max-age=31536000, immutable"
_DOCS_PATHS = ("/docs", "/openapi.json")  # la documentación interactiva carga scripts de otro sitio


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
    app.state.web_usage_cache = OfficialCache()  # uso oficial de Tavily, como mucho cada 5 min (§21)
    install_error_handlers(app)

    @app.middleware("http")
    async def no_store_and_log(request: Request, call_next):
        start = time.perf_counter()
        response = await call_next(request)
        ms = (time.perf_counter() - start) * 1000
        path = request.url.path
        cacheable = path.startswith("/assets/") and response.status_code == 200
        response.headers["Cache-Control"] = ASSET_CACHE if cacheable else "no-store"
        for name, value in SECURITY_HEADERS.items():
            if name == "Content-Security-Policy" and settings.docs and path.startswith(_DOCS_PATHS):
                continue
            response.headers[name] = value
        if path == guide.GUIDE_PATH or path.startswith(f"{guide.GUIDE_PATH}/"):
            response.headers["X-Robots-Tag"] = guide.NO_INDEX  # pública, pero fuera de los buscadores
        if request.headers.get("x-forwarded-proto", request.url.scheme) == "https":
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        response.headers["Server-Timing"] = f"app;dur={ms:.1f}"  # tiempo del servidor, sin la red
        access_log.info("%s %s %s %.0f ms", request.method, request.url.path, response.status_code, ms)
        return response

    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(library.router)
    app.include_router(uploads.router)
    app.include_router(evidences.router)
    app.include_router(export.router)
    app.include_router(sources.router)
    app.include_router(vocabulary.router)
    guide.install(app)

    if settings.frontend_dir is not None:
        index = settings.frontend_dir / "index.html"

        @app.get("/")
        def interface() -> FileResponse:
            """La interfaz (sin texto de documentos: los pide luego con la sesión)."""
            return FileResponse(index, media_type="text/html; charset=utf-8")

        app.mount("/assets", StaticFiles(directory=settings.frontend_dir / "assets", check_dir=False), name="assets")
    return app
