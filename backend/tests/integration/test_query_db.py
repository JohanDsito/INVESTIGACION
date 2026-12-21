"""Consultas compiladas en PostgreSQL: frases, exclusiones y avisos (tarea 2 del Paso 3).

La tabla ``data/busqueda_frases.csv`` es prueba permanente: cada fila dice si un texto debe
coincidir con una consulta escrita como la escribiría el investigador.
"""

import csv
import json
import re
import uuid
from pathlib import Path

import psycopg
import pytest
from psycopg import sql

from api.db.load_json import load_document, read_document
from api.db.migrate import apply_migrations
from api.search.compile import QueryError, compile_query, match_condition
from api.search.query import parse_query

pytestmark = pytest.mark.postgres

DATA = Path(__file__).resolve().parents[1] / "data" / "busqueda_frases.csv"
MIGRATIONS_DIR = Path(__file__).resolve().parents[3] / "db" / "migrations"


def _rows():
    with DATA.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


ROWS = _rows()


@pytest.fixture(scope="module")
def query_db(pg_cluster):
    name = f"t_query_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(pg_cluster.url(), autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{name}" TEMPLATE template0 ENCODING \'UTF8\'')
    url = pg_cluster.url(name)
    try:
        with psycopg.connect(url) as conn:
            apply_migrations(conn, MIGRATIONS_DIR)
        yield url
    finally:
        with psycopg.connect(pg_cluster.url(), autocommit=True) as admin:
            admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


@pytest.fixture(scope="module")
def conn(query_db):
    with psycopg.connect(query_db, autocommit=True) as connection:
        yield connection


def _matches(conn, query: str, text: str) -> bool:
    compiled = compile_query(conn, parse_query(query))
    cond = match_condition(compiled, sql.Identifier("t", "body"))
    stmt = sql.SQL("SELECT {} FROM (VALUES (%s)) AS t(body)").format(cond)
    return conn.execute(stmt, (text,)).fetchone()[0]


def test_table_is_well_formed(search_report):
    search_report.append(f"Frases y exclusiones: {len(ROWS)} casos en {DATA.name} (deben pasar todos)")
    assert len(ROWS) >= 30
    for row in ROWS:
        assert row["esperado"] in ("si", "no"), row
        assert row["grupo"] in ("frase", "exclusion", "palabras"), row


@pytest.mark.parametrize("row", ROWS, ids=[f"{r['consulta']} | {r['texto']}" for r in ROWS])
def test_phrase_and_exclusion_table(conn, row):
    got = _matches(conn, row["consulta"], row["texto"])
    assert got == (row["esperado"] == "si"), row["nota"]


def test_native_phrase_operator_misses_the_mixed_case(conn):
    """Por qué no se usa <->: falla si una palabra coincide solo por A y la otra solo por B."""
    native = conn.execute(
        "SELECT es_tsvector('la economía, pedagogía') "
        "@@ tsquery_phrase(es_tsquery('economia'), es_tsquery('pedagogica'))"
    ).fetchone()[0]
    assert native is False
    assert _matches(conn, '"economia pedagogica"', "la economía, pedagogía")


def test_only_stopwords_is_an_error_in_spanish(conn):
    with pytest.raises(QueryError, match="palabras vacías"):
        compile_query(conn, parse_query("de la"))


def test_only_exclusions_is_an_error_in_spanish(conn):
    with pytest.raises(QueryError, match="al menos una palabra"):
        compile_query(conn, parse_query("-escuela"))


def test_ignored_parts_are_reported(conn):
    compiled = compile_query(conn, parse_query('escuela -la "de el"'))
    joined = " ".join(compiled.warnings)
    assert "«la»" in joined
    assert "«de el»" in joined


def test_rank_words_cover_words_and_phrases(conn):
    compiled = compile_query(conn, parse_query('campo "capital cultural" -escuela'))
    assert max(compiled.rank_word_of) == 3  # campo, capital, cultural; no la excluida
    assert "escuel" not in compiled.rank_lexemes


# --- Con un libro real: una frase tomada del propio texto -------------------------------------


@pytest.fixture(scope="module")
def respuestas_db(pg_cluster, book_json):
    data = read_document(book_json("respuestas"))
    name = f"t_qbook_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(pg_cluster.url(), autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{name}" TEMPLATE template0 ENCODING \'UTF8\'')
    url = pg_cluster.url(name)
    try:
        with psycopg.connect(url) as c:
            apply_migrations(c, MIGRATIONS_DIR)
            load_document(c, data)
        yield url, data
    finally:
        with psycopg.connect(pg_cluster.url(), autocommit=True) as admin:
            admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


def _five_words(text: str) -> list[str]:
    """Cinco palabras seguidas del centro del texto, sin signos que la sintaxis interpreta."""
    tokens = [re.sub(r"[\"“”«»]", "", t) for t in text.split()]
    tokens = [t for t in tokens if t and not t.startswith("-")]
    mid = len(tokens) // 2
    return tokens[mid : mid + 5]


@pytest.mark.fixtures_required
def test_phrase_from_the_book_finds_its_chunk(respuestas_db):
    url, data = respuestas_db
    chunk = next(c for c in data["chunks"] if c["pdf_page_start"] == 40 and c["pdf_page_end"] == 40)
    words = _five_words(chunk["text"])
    with psycopg.connect(url) as conn:
        for phrase, should_match in ((words, True), (list(reversed(words)), False)):
            compiled = compile_query(conn, parse_query('"' + " ".join(phrase) + '"'))
            cond = match_condition(compiled, sql.Identifier("c", "text"))
            hit = conn.execute(
                sql.SQL("SELECT {} FROM chunks c WHERE c.chunk_index = %s").format(cond),
                (chunk["index"],),
            ).fetchone()[0]
            assert hit is should_match, json.dumps(phrase, ensure_ascii=False)
