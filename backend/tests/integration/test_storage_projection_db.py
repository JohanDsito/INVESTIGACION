"""Medición real del espacio con los dos libros y proyección a 15.000 páginas (CLAUDE.md §13).

Método (una biblioteca que crece):
  1. Ronda 1: se cargan los dos libros. La primera carga sobre tablas vacías paga un costo
     fijo: la lista pendiente de cada índice GIN (hasta 4 MB, ``gin_pending_list_limit``)
     deja páginas libres en el archivo del índice que las cargas siguientes reutilizan.
  2. Rondas 2 y 3: se cargan copias de cada libro (otro sha256 y otro DOC_ID). Lo que crece
     cada carga, dividido entre sus páginas, es el costo marginal por página de ese libro.
  3. Proyección = base vacía + costo fijo + costo marginal del libro más caro × 15.000.

Se mide después de VACUUM ANALYZE (como haría el autovacuum), sobre las tablas de ``public``
(datos con TOAST + índices). Las copias repiten el vocabulario: un corpus real tendrá más
palabras distintas y los índices crecerán algo más (ver docs/modelo_datos.md). No incluye lo
que Supabase ocupa por su cuenta (esquemas auth, storage…): eso se mide en la tarea 9.

Las cifras se muestran al final de pytest, en la sección "Espacio".
"""

import copy
import hashlib
import uuid
from pathlib import Path

import psycopg
import pytest

from api.db.load_json import load_document, read_document
from api.db.migrate import apply_migrations
from api.db.storage import storage_usage, table_sizes

pytestmark = [pytest.mark.postgres, pytest.mark.fixtures_required]

MIGRATIONS_DIR = Path(__file__).resolve().parents[3] / "db" / "migrations"
TARGET_PAGES = 15_000
LIMIT_BYTES = 500_000_000
WARN_BYTES = 400_000_000
BOOKS = ("respuestas", "oficio")
ROUNDS = 3


def _mb(value: float) -> str:
    return f"{value / 1_000_000:.1f}".replace(".", ",") + " MB"


def _kb(value: float) -> str:
    return f"{value / 1_000:.1f}".replace(".", ",") + " kB"


def _measure(url: str) -> tuple[int, dict[str, tuple[int, int]]]:
    """Tras VACUUM ANALYZE: bytes de toda la base y, por tabla de public, (datos, índices)."""
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute("VACUUM ANALYZE")
    with psycopg.connect(url) as conn:
        used = storage_usage(conn).used_bytes
        tables = {t.table_name: (t.table_bytes, t.index_bytes) for t in table_sizes(conn)}
    return used, tables


def _total(tables: dict[str, tuple[int, int]]) -> int:
    return sum(data + index for data, index in tables.values())


def _copy(doc: dict, n: int) -> dict:
    """El mismo libro como si fuera otro documento (otro PDF, otro DOC_ID)."""
    out = copy.deepcopy(doc)
    out["document"]["sha256"] = hashlib.sha256(f"copia-{n}".encode()).hexdigest()
    out["document"]["doc_id"] = f"DOC-{800 + n}"
    return out


@pytest.fixture(scope="module")
def measurement(pg_cluster, book_json):
    data = {book: read_document(book_json(book)) for book in BOOKS}
    name = f"t_size_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(pg_cluster.url(), autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{name}" TEMPLATE template0 ENCODING \'UTF8\'')
    url = pg_cluster.url(name)
    try:
        with psycopg.connect(url) as conn:
            apply_migrations(conn, MIGRATIONS_DIR)
        empty_db, empty_tables = _measure(url)
        loads = []  # (ronda, libro, páginas, fragmentos, bytes añadidos, por tabla)
        previous = empty_tables
        n = 0
        for round_no in range(1, ROUNDS + 1):
            for book in BOOKS:
                n += 1
                doc = data[book] if round_no == 1 else _copy(data[book], n)
                with psycopg.connect(url) as conn:
                    result = load_document(conn, doc)
                _, tables = _measure(url)
                delta = {
                    t: (tables[t][0] - previous.get(t, (0, 0))[0], tables[t][1] - previous.get(t, (0, 0))[1])
                    for t in tables
                }  # fmt: skip
                loads.append((round_no, book, result.pages, result.chunks, _total(tables) - _total(previous), delta))
                previous = tables
        final_db, _ = _measure(url)
        yield {"empty_db": empty_db, "final_db": final_db, "loads": loads}
    finally:
        with psycopg.connect(pg_cluster.url(), autocommit=True) as admin:
            admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


def _analysis(m):
    loads = m["loads"]
    marginal = {}
    for book in BOOKS:
        later = [(pages, added) for r, b, pages, _, added, _ in loads if b == book and r > 1]
        marginal[book] = sum(a for _, a in later) / sum(p for p, _ in later)
    first = [(b, pages, added) for r, b, pages, _, added, _ in loads if r == 1]
    fixed = sum(added for _, _, added in first) - sum(marginal[b] * pages for b, pages, _ in first)
    worst = max(marginal.values())
    projection = m["empty_db"] + fixed + worst * TARGET_PAGES
    return marginal, fixed, worst, projection


def test_projection_to_15000_pages_stays_below_the_80_percent_warning(measurement, size_report):
    m = measurement
    marginal, fixed, worst, projection = _analysis(m)
    pages_until_warning = int((WARN_BYTES - m["empty_db"] - fixed) / worst)
    total_pages = sum(load[2] for load in m["loads"])

    lines = [f"Base vacía con las migraciones: {_mb(m['empty_db'])}"]
    for round_no, book, pages, chunks, added, delta in m["loads"]:
        lines.append(
            f"Ronda {round_no}, {book:<10} {pages} pág., {chunks} frag.: +{_mb(added)} "
            f"({_kb(added / pages)}/pág.; chunks: datos {_mb(delta['chunks'][0])}, "
            f"índices {_mb(delta['chunks'][1])})"
        )
    lines.append(f"Costo fijo de los índices GIN (primera carga): {_mb(fixed)}")
    for book in BOOKS:
        lines.append(f"Costo marginal por página, {book}: {_kb(marginal[book])}")
    lines.append(f"Base completa tras {total_pages} páginas: {_mb(m['final_db'])}")
    percent = f"{projection / LIMIT_BYTES * 100:.1f}".replace(".", ",")
    lines.append(
        f"Proyección a 15.000 páginas (libro más caro): {_mb(projection)} = {percent} % de 500 MB"
    )
    lines.append(
        "Páginas que caben hasta el aviso del 80 %: unas " + f"{pages_until_warning:,}".replace(",", ".")
    )
    size_report.extend(lines)

    assert all(added > 0 for *_, added, _ in m["loads"])
    assert fixed >= 0
    assert projection < WARN_BYTES


def test_chunks_and_pages_are_most_of_the_space(measurement):
    for *_, added, delta in measurement["loads"]:
        main = sum(sum(delta[t]) for t in ("pages", "chunks"))
        assert main >= 0.9 * added
