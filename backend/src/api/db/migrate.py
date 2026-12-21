"""Migraciones SQL: solo hacia adelante, cada una en su transacción, con control de huella.

Reglas (CLAUDE.md §13):

- Los archivos viven en ``db/migrations/`` y se llaman ``NNNN_nombre.sql`` (minúsculas,
  dígitos y guiones bajos). Se aplican en orden de número.
- Cada migración aplicada queda en ``admin.schema_migrations`` con su huella (SHA-256 del
  texto, sin distinguir finales de línea CRLF/LF). El esquema ``admin`` no es ``public``, así
  que la API de datos de Supabase no lo expone.
- Si una migración ya aplicada se modifica, se renombra o desaparece, no se aplica nada más:
  una migración aplicada no se cambia nunca, se escribe otra nueva.
- Tampoco se aplica una migración nueva con número menor que la última aplicada.
- Cada migración corre en su propia transacción: si falla, no deja nada a medias ni queda
  registrada. Un bloqueo consultivo de transacción evita que dos procesos migren a la vez
  (sirve también a través del *pooler* de Supabase).
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import psycopg
from psycopg.pq import TransactionStatus

# Clave arbitraria y fija del bloqueo consultivo de las migraciones.
LOCK_KEY = 7_261_001

_FILENAME = re.compile(r"^(\d{4})_([a-z0-9]+(?:_[a-z0-9]+)*)\.sql$")

_CREATE_CONTROL_TABLE = """
CREATE SCHEMA IF NOT EXISTS admin;
CREATE TABLE IF NOT EXISTS admin.schema_migrations (
    version    text PRIMARY KEY CHECK (version ~ '^[0-9]{4}$'),
    name       text NOT NULL UNIQUE,
    checksum   text NOT NULL,
    applied_at timestamptz NOT NULL DEFAULT now()
);
"""


class MigrationError(Exception):
    """Problema con las migraciones. El mensaje está en español y nombra el archivo."""


@dataclass(frozen=True)
class Migration:
    version: str  # "0001"
    name: str  # "0001_extensions" (nombre del archivo sin .sql)
    path: Path
    sql: str
    checksum: str


def checksum(sql: str) -> str:
    """SHA-256 del texto con finales de línea normalizados a LF."""
    normalized = sql.replace("\r\n", "\n").replace("\r", "\n")
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def discover(directory: Path) -> list[Migration]:
    """Lista las migraciones de la carpeta, ordenadas por número. Ignora lo que no es .sql."""
    directory = Path(directory)
    if not directory.is_dir():
        raise MigrationError(f"No existe la carpeta de migraciones: {directory}")
    found: dict[str, Migration] = {}
    for path in sorted(directory.iterdir()):
        if not path.is_file() or path.suffix.lower() != ".sql":
            continue
        match = _FILENAME.match(path.name)
        if match is None:
            raise MigrationError(
                f"Nombre de migración inválido: {path.name}. "
                "Debe ser NNNN_nombre.sql (4 dígitos, minúsculas y guiones bajos)."
            )
        try:
            sql = path.read_bytes().decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise MigrationError(f"La migración {path.name} no está en UTF-8.") from exc
        version = match.group(1)
        if version in found:
            raise MigrationError(
                f"Número de migración repetido {version}: {found[version].path.name} y {path.name}."
            )
        found[version] = Migration(version, path.stem, path, sql, checksum(sql))
    return [found[v] for v in sorted(found)]


def _lock(conn: psycopg.Connection) -> None:
    conn.execute("SELECT pg_advisory_xact_lock(%s)", (LOCK_KEY,))


def _applied(conn: psycopg.Connection) -> dict[str, tuple[str, str]]:
    rows = conn.execute("SELECT version, name, checksum FROM admin.schema_migrations").fetchall()
    return {version: (name, digest) for version, name, digest in rows}


def _check_applied(applied: dict[str, tuple[str, str]], files: dict[str, Migration]) -> None:
    for version in sorted(applied):
        name, digest = applied[version]
        current = files.get(version)
        if current is None:
            raise MigrationError(
                f"La migración aplicada {name} ya no está en la carpeta. "
                "Las migraciones aplicadas no se borran."
            )
        if current.name != name:
            raise MigrationError(
                f"La migración aplicada {name} aparece ahora como {current.name}. "
                "Las migraciones aplicadas no se renombran."
            )
        if current.checksum != digest:
            raise MigrationError(
                f"La migración {name} fue modificada después de aplicarse. "
                "Las migraciones aplicadas no se modifican: escribe una migración nueva."
            )


def _first_line(exc: BaseException) -> str:
    text = str(exc).strip()
    return text.splitlines()[0] if text else exc.__class__.__name__


def apply_migrations(
    conn: psycopg.Connection,
    directory: Path,
    on_applied: Callable[[Migration], None] | None = None,
) -> list[Migration]:
    """Aplica las migraciones pendientes y devuelve las que aplicó, en orden.

    La conexión debe estar libre (sin transacción abierta): cada migración se confirma por
    separado.
    """
    migrations = discover(directory)
    files = {m.version: m for m in migrations}
    if conn.info.transaction_status != TransactionStatus.IDLE:
        raise MigrationError("La conexión tiene una transacción abierta; no se puede migrar.")

    with conn.transaction():
        _lock(conn)
        conn.execute(_CREATE_CONTROL_TABLE)
        applied = _applied(conn)
        _check_applied(applied, files)

    pending = [m for m in migrations if m.version not in applied]
    if applied and pending:
        last = max(applied)
        late = [m.name for m in pending if m.version < last]
        if late:
            raise MigrationError(
                f"La migración {', '.join(late)} tiene un número menor que la última aplicada "
                f"({applied[last][0]}). Las migraciones van solo hacia adelante: usa un número mayor."
            )

    done: list[Migration] = []
    for migration in pending:
        try:
            with conn.transaction():
                _lock(conn)
                current = _applied(conn)
                if migration.version in current:  # la aplicó otro proceso mientras tanto
                    _check_applied({migration.version: current[migration.version]}, files)
                    continue
                conn.execute(migration.sql)
                conn.execute(
                    "INSERT INTO admin.schema_migrations (version, name, checksum) "
                    "VALUES (%s, %s, %s)",
                    (migration.version, migration.name, migration.checksum),
                )
        except psycopg.Error as exc:
            raise MigrationError(
                f"Falló la migración {migration.name}; no se aplicó nada de ella. "
                f"Error de PostgreSQL: {_first_line(exc)}"
            ) from exc
        done.append(migration)
        if on_applied is not None:
            on_applied(migration)
    return done
