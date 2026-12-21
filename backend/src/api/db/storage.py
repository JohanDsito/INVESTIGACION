"""Espacio usado por la base de datos (migración 0006): total, límite, aviso y tamaño por tabla."""

from __future__ import annotations

from dataclasses import dataclass

import psycopg


@dataclass(frozen=True)
class StorageUsage:
    used_bytes: int
    limit_bytes: int
    warn_bytes: int
    warn_ratio: float
    used_ratio: float
    warning: bool


@dataclass(frozen=True)
class TableSize:
    table_name: str
    table_bytes: int
    index_bytes: int
    total_bytes: int


def storage_usage(conn: psycopg.Connection) -> StorageUsage:
    row = conn.execute(
        "SELECT u.used_bytes, u.limit_bytes, u.warn_bytes, s.warn_ratio::float8, u.used_ratio, u.warning "
        "FROM admin.storage_usage() u CROSS JOIN admin.storage_settings s"
    ).fetchone()
    return StorageUsage(*row)


def table_sizes(conn: psycopg.Connection) -> list[TableSize]:
    """Tablas de ``public`` de mayor a menor (datos con TOAST + índices)."""
    rows = conn.execute(
        "SELECT table_name, table_bytes, index_bytes, total_bytes FROM admin.table_sizes()"
    ).fetchall()
    return [TableSize(*row) for row in rows]
