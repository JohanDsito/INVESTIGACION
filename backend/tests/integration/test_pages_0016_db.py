"""Migración 0016: páginas cuya capa de texto no es fiable (esquema 1.1 del JSON del procesador).

Paso 4, tarea 7: una página que falla la comprobación de seguridad del procesador ya no rechaza el
documento. Se rehace con OCR (text_source 'ocr') o queda fallida, sin texto (text_source 'none'); en
los dos casos su capa de texto queda como 'unreadable'.
"""

import psycopg
import pytest

from api.db.load_json import load_document

pytestmark = pytest.mark.postgres

def pages(url):
    with psycopg.connect(url) as conn:
        return conn.execute(
            "SELECT pdf_page, text_source, text_layer_status, printed_page, printed_needs_review, clean_text "
            "FROM pages ORDER BY pdf_page"
        ).fetchall()


def test_a_failed_page_loads_without_text_and_to_review(migrated_db, make_document, unreadable_page):
    with psycopg.connect(migrated_db) as conn:
        result = load_document(conn, unreadable_page(make_document(), "none"))
    assert (result.pages, result.chunks) == (3, 3)
    assert pages(migrated_db)[2] == (3, "none", "unreadable", None, True, "")
    assert [p[1] for p in pages(migrated_db)[:2]] == ["pdf_text_layer", "pdf_text_layer"]


def test_a_page_redone_with_ocr_loads(migrated_db, make_document, unreadable_page):
    with psycopg.connect(migrated_db) as conn:
        load_document(conn, unreadable_page(make_document(), "ocr"))
    assert pages(migrated_db)[2][:3] == (3, "ocr", "unreadable")


def test_schema_1_0_still_loads(migrated_db, make_document):
    with psycopg.connect(migrated_db) as conn:
        assert load_document(conn, make_document()).pages == 3


@pytest.mark.parametrize(
    ("source", "status"),
    [("none", "text"), ("none", "no_text"), ("magia", "text"), ("pdf_text_layer", "ilegible")],
)
def test_the_database_rejects_inconsistent_values(migrated_db, make_document, source, status):
    with psycopg.connect(migrated_db) as conn:
        load_document(conn, make_document())
        with pytest.raises(psycopg.errors.CheckViolation):
            conn.execute(
                "UPDATE pages SET text_source = %s, text_layer_status = %s WHERE pdf_page = 1", (source, status)
            )
