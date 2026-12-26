"""Evidencias con *Respuestas* (criterio 1 del Paso 4): un extracto de la PDF 40 queda en la p. 44.

El texto se toma del JSON al ejecutar: el repositorio no guarda texto de los libros.
"""

import psycopg
import pytest

from api.auth.accounts import create_user
from api.db.load_json import load_document, read_document
from api.evidences import Actor, locate_in_chunk, save_from_chunk

pytestmark = [pytest.mark.postgres, pytest.mark.fixtures_required]


@pytest.fixture
def conn(migrated_db, book_json):
    with psycopg.connect(migrated_db) as connection:
        load_document(connection, read_document(book_json("respuestas")))
        user_id = create_user(connection, "investigador", "contraseña-de-prueba-larga")
        connection.actor = Actor(user_id, "investigador")
        yield connection


def _segments(conn, chunk_id):
    return conn.execute(
        """
        SELECT (s.span->>'pdf_page')::integer,
               substr(p.clean_text, (s.span->>'char_start')::integer + 1,
                      (s.span->>'char_end')::integer - (s.span->>'char_start')::integer)
        FROM chunks c
        CROSS JOIN LATERAL jsonb_array_elements(c.page_spans) WITH ORDINALITY AS s(span, ord)
        JOIN pages p ON p.document_id = c.document_id AND p.pdf_page = (s.span->>'pdf_page')::integer
        WHERE c.id = %s ORDER BY s.ord
        """,
        (chunk_id,),
    ).fetchall()


def test_excerpt_from_pdf_40_is_saved_as_printed_page_44(conn):
    chunk_id, text = conn.execute(
        "SELECT id, text FROM chunks WHERE pdf_page_start = 40 AND pdf_page_end = 40 ORDER BY chunk_index LIMIT 1"
    ).fetchone()
    words = text.split()
    excerpt = " ".join(words[5:25])
    ev = save_from_chunk(conn, conn.actor, chunk_id, excerpt).evidence
    assert (ev.pdf_page_start, ev.pdf_page_end) == (40, 40)
    assert (ev.printed_page_start, ev.printed_confidence_start) == ("44", "high")
    assert ev.page_locator == "p. 44"
    assert [p.is_sure for p in ev.pages] == [True]


def test_excerpt_across_pdf_40_and_41_is_saved_as_pages_44_to_45(conn):
    chunk_id, text = conn.execute(
        "SELECT id, text FROM chunks WHERE pdf_page_start = 40 AND pdf_page_end = 41 ORDER BY chunk_index LIMIT 1"
    ).fetchone()
    (p40, seg40), (p41, seg41) = _segments(conn, chunk_id)
    assert (p40, p41) == (40, 41)
    excerpt = " ".join(seg40.split()[-6:] + seg41.split()[:6])
    ev = save_from_chunk(conn, conn.actor, chunk_id, excerpt).evidence
    assert (ev.pdf_page_start, ev.pdf_page_end) == (40, 41)
    assert ev.page_locator == "pp. 44–45"

    only_41 = " ".join(seg41.split()[2:12])
    ev = save_from_chunk(conn, conn.actor, chunk_id, only_41).evidence
    assert (ev.pdf_page_start, ev.page_locator) == (41, "p. 45")


def test_locate_gives_p_44_for_an_excerpt_of_pdf_40_before_saving(conn):
    chunk_id, text = conn.execute(
        "SELECT id, text FROM chunks WHERE pdf_page_start = 40 AND pdf_page_end = 40 ORDER BY chunk_index LIMIT 1"
    ).fetchone()
    excerpt = " ".join(text.split()[5:25])
    found = locate_in_chunk(conn, chunk_id, excerpt)
    assert found.page_label == "p. 44"
    assert [(p.pdf_page, p.printed_page, p.confidence, p.is_sure) for p in found.excerpt.pages] == [
        (40, "44", "high", True)
    ]
    assert conn.execute("SELECT count(*) FROM evidences").fetchone() == (0,)
