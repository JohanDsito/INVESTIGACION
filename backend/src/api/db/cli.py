"""Comando ``python -m api.db``: herramientas de base de datos del backend.

Subcomandos de la tarea 1: ``migrar``. Los mensajes están en español. La cadena de conexión
(``DATABASE_URL``) nunca se imprime: solo se muestran servidor, puerto y base de datos.

Códigos de salida: 0 bien, 1 error, 130 interrumpido.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import psycopg
from psycopg.conninfo import conninfo_to_dict

from .config import ConfigError, database_url, default_env_file, find_repo_root
from .migrate import Migration, MigrationError, apply_migrations, discover

DEFAULT_CONNECT_TIMEOUT = 15  # segundos; la URL puede fijar otro con connect_timeout


class CliError(Exception):
    """Error que se muestra al usuario tal cual, sin traza."""


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m api.db",
        description="Herramientas de base de datos del sistema (migraciones y cargas).",
    )
    sub = parser.add_subparsers(dest="command", required=True, metavar="subcomando")
    migrar = sub.add_parser(
        "migrar",
        help="aplica las migraciones pendientes",
        description=(
            "Aplica, en orden, las migraciones de db/migrations que falten en la base de datos "
            "indicada por DATABASE_URL (variable de entorno o archivo .env)."
        ),
    )
    migrar.add_argument(
        "--migraciones",
        type=Path,
        metavar="CARPETA",
        help="carpeta de migraciones (por defecto, db/migrations del repositorio)",
    )
    return parser


def _migrations_dir(arg: Path | None, cwd: Path) -> Path:
    if arg is not None:
        return arg
    root = find_repo_root(cwd) or find_repo_root(Path(__file__).parent)
    if root is None:
        raise CliError("No se encontró la carpeta db/migrations. Indícala con --migraciones.")
    return root / "db" / "migrations"


def _connection_params(url: str) -> dict[str, str]:
    try:
        params = conninfo_to_dict(url)
    except psycopg.Error:
        # El mensaje de psycopg podría repetir la cadena, con la contraseña: no se muestra.
        raise CliError("DATABASE_URL no es una cadena de conexión válida.") from None
    params.setdefault("connect_timeout", str(DEFAULT_CONNECT_TIMEOUT))
    return {k: str(v) for k, v in params.items()}


def _describe(params: dict[str, str]) -> str:
    host = params.get("host", "localhost")
    port = params.get("port", "5432")
    dbname = params.get("dbname", params.get("user", ""))
    return f"{host}:{port}/{dbname}"


def _connect(params: dict[str, str]) -> psycopg.Connection:
    try:
        return psycopg.connect(**params)
    except psycopg.Error as exc:
        message = str(exc).strip()
        password = params.get("password")
        if password:
            message = message.replace(password, "***")
        raise CliError(f"No se pudo conectar a la base de datos: {message}") from None


def _cmd_migrar(args: argparse.Namespace) -> int:
    cwd = Path.cwd()
    directory = _migrations_dir(args.migraciones, cwd)
    discover(directory)  # valida los archivos antes de conectar
    params = _connection_params(database_url(os.environ, default_env_file(cwd)))
    print(f"Base de datos: {_describe(params)}")
    print(f"Migraciones: {directory}")

    def report(migration: Migration) -> None:
        print(f"  Aplicada: {migration.name}", flush=True)

    with _connect(params) as conn:
        applied = apply_migrations(conn, directory, on_applied=report)
    if applied:
        print(f"Listo: {len(applied)} migración(es) aplicada(s).")
    else:
        print("No hay migraciones pendientes.")
    return 0


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = _build_parser().parse_args(argv)
    try:
        if args.command == "migrar":
            return _cmd_migrar(args)
        raise CliError(f"Subcomando desconocido: {args.command}")
    except (CliError, ConfigError, MigrationError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Interrumpido.", file=sys.stderr)
        return 130
