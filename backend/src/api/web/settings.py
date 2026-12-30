"""Configuración de la API, leída de variables de entorno (en Render) o del archivo ``.env``.

- ``DATABASE_URL`` (obligatoria): cadena de conexión. Nunca se imprime ni se registra.
- ``API_POOL_MAX`` (1–10, por defecto 4): conexiones del pool. El pooler de Supabase da 15 por
  rol en el plan gratis; se deja sitio para los comandos (CLAUDE.md §15, tarea 0).
- ``API_RANK_LIMIT`` (0–1.000.000; por defecto el del motor, 1.000): coincidencias por encima
  de las cuales los resultados no se ordenan por relevancia; 0 = ordenar siempre.
- ``API_APPROXIMATE_TIMEOUT_MS`` (0–30.000; por defecto 2.000): corte de la búsqueda aproximada;
  0 = sin corte.
- ``STORAGE_ENDPOINT``, ``STORAGE_BUCKET``, ``STORAGE_ACCESS_KEY_ID``,
  ``STORAGE_SECRET_ACCESS_KEY`` y ``STORAGE_REGION`` (opcional): almacenamiento de archivos
  compatible con S3 (:mod:`api.storage`). Todas o ninguna; sin ninguna, la descarga de PDF y la
  subida responden 503. Como ``DATABASE_URL``, del entorno o del ``.env``; nunca se imprimen.
- ``FRONTEND_DIR`` (opcional): carpeta de la interfaz compilada (``npm run build``), con su
  ``index.html``. Sin ella se busca ``frontend/dist`` en la carpeta de trabajo y en la de arriba;
  si no está, la API funciona igual y ``/`` responde 404.
- ``OPENALEX_API_KEY`` (opcional): clave de OpenAlex para «Buscar fuentes» (CLAUDE.md §17). Sin ella
  OpenAlex responde igual, pero con un presupuesto diario compartido por toda la IP (en Render, IP
  compartida). Del entorno o del ``.env``; nunca se imprime ni se registra.
- ``TAVILY_API_KEY`` (opcional): clave de Tavily para la búsqueda web en los sitios elegidos (CLAUDE.md §21).
  Sin ella (y sin ``BRAVE_API_KEY``), los grupos «Web · …» salen como no configurados. Del entorno o del
  ``.env``; nunca se imprime ni se registra.
- ``BRAVE_API_KEY`` (opcional): respaldo de Tavily cuando se acaba su cupo. Sin ella, Brave queda inactivo.
- ``TAVILY_MONTHLY_CREDITS`` (1–1.000.000, por defecto 1.000, el plan gratis): créditos del mes, para contar
  cuántas búsquedas quedan cuando Tavily no da su propio número.
- ``SOURCES_TIMEOUT_S`` (1–30, por defecto 10): segundos que se espera a cada fuente externa.
- ``SOURCES_DISABLED`` (opcional): fuentes externas que no se consultan, separadas por comas
  (``openalex``, ``worldbank``, ``eric``, ``lareferencia``). Para apagar una fuente que bloquea al
  servidor sin tocar el código (CLAUDE.md §18); la pantalla lo dice y ofrece buscar a mano.
- ``DESKTOP_MIN_VERSION`` (por defecto ``0.0.0``): versión más vieja del programa del PC del cliente
  que se acepta (CLAUDE.md §20). Una más vieja, o sin versión, recibe 426 «hay una versión nueva».
- ``DESKTOP_GUIDE_URL`` (opcional, ``https://``): enlace a la guía del programa, que va en ese aviso.
- ``API_DOCS`` (``1`` para activarla): documentación interactiva en ``/docs``. Apagada por
  defecto: toda ruta salvo ``/health`` exige sesión, y ``/docs`` no la exige.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from api.db.config import ConfigError, connection_params, database_url, default_env_file, parse_env_file
from api.search.engine import APPROXIMATE_TIMEOUT_MS, RANK_LIMIT
from api.sources.model import SOURCE_NAMES
from api.storage import StorageConfigError, StorageSettings, storage_settings

POOL_MAX_DEFAULT = 4
SOURCES_TIMEOUT_DEFAULT = 10
POOL_MAX_LIMIT = 10


@dataclass(frozen=True)
class Settings:
    database: dict[str, str] = field(repr=False)  # parámetros de conexión (con la contraseña)
    pool_max: int = POOL_MAX_DEFAULT
    pool_timeout: float = 10.0  # segundos esperando una conexión libre antes de responder 503
    statement_timeout_ms: int = 30_000  # ninguna consulta de la API pasa de 30 s
    docs: bool = False
    rank_limit: int = RANK_LIMIT  # 0 = ordenar siempre por relevancia
    approximate_timeout_ms: int = APPROXIMATE_TIMEOUT_MS  # 0 = sin corte
    storage: StorageSettings | None = None  # None: sin almacenamiento de archivos (503)
    frontend_dir: Path | None = None  # interfaz compilada; None: no se sirve
    openalex_api_key: str | None = field(default=None, repr=False)  # None: sin clave (presupuesto compartido)
    tavily_api_key: str | None = field(default=None, repr=False)  # búsqueda web (§21)
    brave_api_key: str | None = field(default=None, repr=False)  # respaldo de Tavily; None: inactivo
    tavily_monthly_credits: int = 1000  # créditos del mes (plan gratis)
    sources_timeout: float = SOURCES_TIMEOUT_DEFAULT  # segundos por fuente externa
    sources_disabled: tuple[str, ...] = ()  # fuentes externas apagadas (SOURCES_DISABLED)
    desktop_min_version: str = "0.0.0"  # versión mínima del programa del PC del cliente
    desktop_guide_url: str | None = None  # guía del programa, para el aviso de versión nueva


_VERSION = re.compile(r"^\d{1,4}(\.\d{1,4}){1,3}$")


def parse_version(raw: str | None) -> tuple[int, ...] | None:
    """``"0.5.0"`` → ``(0, 5, 0)``; ``None`` si no es una versión (de 2 a 4 números)."""
    raw = (raw or "").strip()
    if not _VERSION.match(raw):
        return None
    parts = tuple(int(x) for x in raw.split("."))
    return parts + (0,) * (4 - len(parts))


def _int(environ: Mapping[str, str], name: str, default: int, low: int, high: int) -> int:
    raw = environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        raise ConfigError(f"{name} debe ser un número entero (se recibió «{raw}»).") from None
    if not low <= value <= high:
        raise ConfigError(f"{name} debe estar entre {low} y {high} (se recibió {value}).")
    return value


def find_frontend(start: Path) -> Path | None:
    """``frontend/dist`` con su ``index.html``, en ``start`` o en la carpeta de arriba."""
    for folder in (start, start.parent):
        candidate = folder / "frontend" / "dist"
        if (candidate / "index.html").is_file():
            return candidate
    return None


def _frontend(environ: Mapping[str, str]) -> Path | None:
    raw = environ.get("FRONTEND_DIR", "").strip()
    if not raw:
        return find_frontend(Path.cwd())
    folder = Path(raw)
    if not (folder / "index.html").is_file():
        raise ConfigError(f"FRONTEND_DIR no contiene la interfaz compilada (falta index.html en {folder}).")
    return folder


def load_settings(environ: Mapping[str, str] | None = None, env_file: Path | None = None) -> Settings:
    """Lee la configuración. ``ConfigError`` (en español) si falta algo o no es válido."""
    environ = os.environ if environ is None else environ
    if env_file is None:
        env_file = default_env_file(Path.cwd())
    params = connection_params(database_url(environ, env_file))
    file_values = parse_env_file(env_file) if env_file is not None and env_file.is_file() else {}
    storage_values = {**file_values, **{k: v for k, v in environ.items() if k.startswith("STORAGE_")}}
    try:
        storage = storage_settings(storage_values)
    except StorageConfigError as exc:
        raise ConfigError(str(exc)) from None
    return Settings(
        database=params,
        pool_max=_int(environ, "API_POOL_MAX", POOL_MAX_DEFAULT, 1, POOL_MAX_LIMIT),
        rank_limit=_int(environ, "API_RANK_LIMIT", RANK_LIMIT, 0, 1_000_000),
        approximate_timeout_ms=_int(environ, "API_APPROXIMATE_TIMEOUT_MS", APPROXIMATE_TIMEOUT_MS, 0, 30_000),
        storage=storage,
        docs=environ.get("API_DOCS", "").strip().lower() in ("1", "true", "si", "sí"),
        frontend_dir=_frontend(environ),
        openalex_api_key=_secret(environ, file_values, "OPENALEX_API_KEY"),
        tavily_api_key=_secret(environ, file_values, "TAVILY_API_KEY"),
        brave_api_key=_secret(environ, file_values, "BRAVE_API_KEY"),
        tavily_monthly_credits=_int(environ, "TAVILY_MONTHLY_CREDITS", 1000, 1, 1_000_000),
        sources_timeout=_int(environ, "SOURCES_TIMEOUT_S", SOURCES_TIMEOUT_DEFAULT, 1, 30),
        sources_disabled=_disabled_sources(environ.get("SOURCES_DISABLED", "")),
        desktop_min_version=_min_version(environ.get("DESKTOP_MIN_VERSION", "")),
        desktop_guide_url=_guide_url(environ.get("DESKTOP_GUIDE_URL", "")),
    )


def _secret(environ: Mapping[str, str], file_values: Mapping[str, str], name: str) -> str | None:
    return (environ.get(name) or file_values.get(name) or "").strip() or None


def _min_version(raw: str) -> str:
    raw = raw.strip()
    if not raw:
        return "0.0.0"
    if parse_version(raw) is None:
        raise ConfigError(f"DESKTOP_MIN_VERSION debe ser una versión como 0.5.0 (se recibió «{raw}»).")
    return raw


def _guide_url(raw: str) -> str | None:
    raw = raw.strip()
    if not raw:
        return None
    if not raw.startswith("https://") or any(c.isspace() for c in raw):
        raise ConfigError("DESKTOP_GUIDE_URL debe ser una dirección https:// sin espacios.")
    return raw


def _disabled_sources(raw: str) -> tuple[str, ...]:
    names = {n.strip().lower() for n in raw.split(",") if n.strip()}
    if unknown := sorted(names - set(SOURCE_NAMES)):
        raise ConfigError(
            f"SOURCES_DISABLED tiene fuentes que no existen: {', '.join(unknown)}. "
            f"Las fuentes son: {', '.join(SOURCE_NAMES)}."
        )
    return tuple(s for s in SOURCE_NAMES if s in names)
