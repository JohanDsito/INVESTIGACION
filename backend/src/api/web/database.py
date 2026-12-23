"""Pool de conexiones de la API (``psycopg-pool``).

- Se abre sin esperar a la base: si la base no responde al arrancar, la API arranca igual y
  ``/health`` responde 503 hasta que vuelva.
- Cada conexión fija ``statement_timeout`` al crearse (en modo sesión del pooler de Supabase
  el ajuste dura lo que la conexión).
- Cada petición recibe una conexión con su transacción: se confirma si la ruta termina bien y
  se deshace si falla (lo hace ``pool.connection()``).
"""

from __future__ import annotations

from collections.abc import Iterator

import psycopg
from fastapi import Request
from psycopg_pool import ConnectionPool

from .settings import Settings


class Database:
    def __init__(self, settings: Settings) -> None:
        self._statement_timeout = str(settings.statement_timeout_ms)
        self.pool = ConnectionPool(
            kwargs=settings.database,
            min_size=1,
            max_size=settings.pool_max,
            timeout=settings.pool_timeout,
            open=False,
            configure=self._configure,
            check=ConnectionPool.check_connection,  # descarta conexiones cortadas (Render se duerme)
            name="api",
        )

    def _configure(self, conn: psycopg.Connection) -> None:
        conn.execute("SELECT set_config('statement_timeout', %s, false)", (self._statement_timeout,))
        conn.commit()

    def open(self) -> None:
        self.pool.open(wait=False)

    def close(self) -> None:
        self.pool.close()


def get_conn(request: Request) -> Iterator[psycopg.Connection]:
    """Dependencia de FastAPI: una conexión del pool para la petición."""
    database: Database = request.app.state.database
    with database.pool.connection() as conn:
        yield conn
