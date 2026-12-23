"""Umbral de ``word_similarity`` (pg_trgm) fijado solo para unas consultas."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

import psycopg


@contextmanager
def word_similarity_threshold(conn: psycopg.Connection, value: float) -> Iterator[None]:
    """El operador ``<%`` usa ``pg_trgm.word_similarity_threshold``. Se fija con ``SET LOCAL``
    dentro de una transacción (o punto de guardado) y se restituye al salir; si algo falla,
    el ``ROLLBACK`` también lo restituye."""
    with conn.transaction():
        conn.execute("SELECT extensions.word_similarity('', '')")  # carga pg_trgm y su parámetro
        (previous,) = conn.execute("SELECT current_setting('pg_trgm.word_similarity_threshold')").fetchone()
        conn.execute("SELECT set_config('pg_trgm.word_similarity_threshold', %s, true)", (str(value),))
        yield
        conn.execute("SELECT set_config('pg_trgm.word_similarity_threshold', %s, true)", (previous,))
