"""Errores de la API, siempre en español y con la misma forma: ``{"error": "mensaje"}``.

Las claves del JSON van en inglés, como las rutas; los mensajes, en español.

- Los mensajes por defecto de FastAPI ("Not Found", "Method Not Allowed"…) se traducen.
- Los datos no válidos (422) dicen qué campo falla y por qué, sin repetir lo que se envió.
- Si la base no responde (sin conexión libre o conexión caída): 503.
- Cualquier otro error: 500 con un mensaje genérico. El registro guarda la ruta, el tipo de error
  y la traza, **sin el mensaje del error**: podría llevar texto de un documento o de la consulta
  (CLAUDE.md §15: los registros no guardan texto de los documentos).
"""

from __future__ import annotations

import http
import logging
import traceback

import psycopg
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from psycopg_pool import PoolTimeout
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("api.web")

MESSAGES = {
    400: "La petición no es válida.",
    401: "Inicia sesión para continuar.",
    403: "No tienes permiso para hacer esto.",
    404: "No existe esa dirección.",
    405: "Esa dirección no acepta este método.",
    413: "La petición es demasiado grande.",
    422: "Los datos enviados no son válidos.",
    429: "Demasiados intentos. Espera un momento y vuelve a intentarlo.",
    500: "Error interno del servidor.",
    503: "La base de datos no está disponible en este momento. Vuelve a intentarlo en un minuto.",
}

# Problemas de validación más comunes (códigos de pydantic) → español.
_PROBLEMS = {
    "missing": "falta",
    "int_parsing": "debe ser un número entero",
    "int_type": "debe ser un número entero",
    "float_parsing": "debe ser un número",
    "bool_parsing": "debe ser verdadero o falso",
    "string_type": "debe ser texto",
    "string_too_short": "es demasiado corto",
    "string_too_long": "es demasiado largo",
    "greater_than_equal": "debe ser como mínimo {ge}",
    "less_than_equal": "debe ser como máximo {le}",
    "greater_than": "debe ser mayor que {gt}",
    "less_than": "debe ser menor que {lt}",
    "json_invalid": "no es un JSON válido",
    "model_attributes_type": "debe ser un objeto JSON",
    "dict_type": "debe ser un objeto JSON",
    "list_type": "debe ser una lista",
}


def error_response(status: int, message: str | None = None, headers: dict | None = None, **extra) -> JSONResponse:
    return JSONResponse({"error": message or MESSAGES.get(status, "Error."), **extra}, status_code=status, headers=headers)


def _http_message(exc: StarletteHTTPException) -> str:
    detail = exc.detail
    try:
        default = http.HTTPStatus(exc.status_code).phrase
    except ValueError:
        default = None
    if isinstance(detail, str) and detail and detail != default:
        return detail  # mensaje propio de la API (ya en español)
    return MESSAGES.get(exc.status_code, "Error.")


def _problem(err: dict) -> dict:
    ctx = err.get("ctx") or {}
    template = _PROBLEMS.get(err.get("type", ""), "valor no válido")
    try:
        problem = template.format(**ctx)
    except (KeyError, IndexError):
        problem = "valor no válido"
    field = ".".join(str(part) for part in err.get("loc", ()) if part not in ("body",)) or "petición"
    return {"field": field, "problem": problem}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        return error_response(exc.status_code, _http_message(exc), headers=getattr(exc, "headers", None))

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        return error_response(422, fields=[_problem(e) for e in exc.errors()])

    @app.exception_handler(PoolTimeout)
    async def pool_timeout(request: Request, exc: PoolTimeout):
        logger.warning("Sin conexión libre a la base de datos (%s %s).", request.method, request.url.path)
        return error_response(503)

    @app.exception_handler(psycopg.OperationalError)
    async def database_down(request: Request, exc: psycopg.OperationalError):
        logger.warning("La base de datos no respondió (%s %s): %s.", request.method, request.url.path,
                       type(exc).__name__)  # fmt: skip
        return error_response(503)

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception):
        trace = "".join(traceback.format_tb(exc.__traceback__))
        logger.error("Error no controlado en %s %s: %s\n%s", request.method, request.url.path,
                     type(exc).__name__, trace)  # fmt: skip
        return error_response(500)
