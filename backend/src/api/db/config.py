"""Configuración de las herramientas de base de datos.

La cadena de conexión sale de la variable de entorno ``DATABASE_URL`` o, si no está, de un
archivo ``.env``. Nunca se acepta por la línea de comandos (quedaría en el historial) y
nunca se imprime.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

import psycopg
from psycopg.conninfo import conninfo_to_dict

URL_VARIABLE = "DATABASE_URL"
DEFAULT_CONNECT_TIMEOUT = 15  # segundos; la URL puede fijar otro con connect_timeout


class ConfigError(Exception):
    """Falta configuración o es inválida. El mensaje está en español."""


def parse_env_file(path: Path) -> dict[str, str]:
    """Lee un archivo ``.env`` sencillo: ``CLAVE=valor`` por línea.

    - Las líneas vacías y las que empiezan con ``#`` se ignoran; también ``export``.
    - Un valor entre comillas simples o dobles se toma tal cual, sin las comillas.
    - Un valor sin comillas se toma literal hasta el final de la línea: ``#`` no abre un
      comentario, porque puede formar parte de una contraseña.
    """
    values: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export "):].lstrip()
        key, sep, value = line.partition("=")
        if not sep:
            continue
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key:
            values[key] = value
    return values


def find_repo_root(start: Path) -> Path | None:
    """Primera carpeta, desde ``start`` hacia arriba, que contiene ``db/migrations``."""
    start = start.resolve()
    for directory in (start, *start.parents):
        if (directory / "db" / "migrations").is_dir():
            return directory
    return None


def default_env_file(cwd: Path) -> Path | None:
    """``.env`` de la carpeta actual o, si no hay, el de la raíz del repositorio."""
    candidates = [cwd / ".env"]
    root = find_repo_root(cwd)
    if root is not None:
        candidates.append(root / ".env")
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def database_url(environ: Mapping[str, str], env_file: Path | None) -> str:
    """La variable de entorno manda sobre el archivo ``.env``."""
    url = environ.get(URL_VARIABLE, "").strip()
    if not url and env_file is not None and env_file.is_file():
        url = parse_env_file(env_file).get(URL_VARIABLE, "").strip()
    if not url:
        raise ConfigError(
            f"Falta {URL_VARIABLE}. Defínela en el archivo .env de la raíz del repositorio "
            f"(línea {URL_VARIABLE}=postgresql://...) o como variable de entorno."
        )
    return url


def connection_params(url: str) -> dict[str, str]:
    """Parámetros de conexión de ``url``, con un tiempo de espera por defecto.

    Si la URL no es válida, el mensaje no la repite: podría llevar la contraseña.
    """
    try:
        params = conninfo_to_dict(url)
    except psycopg.Error:
        raise ConfigError(f"{URL_VARIABLE} no es una cadena de conexión válida.") from None
    params.setdefault("connect_timeout", str(DEFAULT_CONNECT_TIMEOUT))
    return {k: str(v) for k, v in params.items()}


def describe(params: Mapping[str, str]) -> str:
    """Servidor, puerto y base de datos, sin usuario ni contraseña."""
    host = params.get("host", "localhost")
    port = params.get("port", "5432")
    dbname = params.get("dbname", params.get("user", ""))
    return f"{host}:{port}/{dbname}"
