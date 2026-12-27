"""«OCR por verificar» (migración 0017) en la búsqueda, el verificador y la API (Paso 4, tarea 7)."""

import psycopg
import pytest
from fastapi.testclient import TestClient

from api.auth import create_user, login
from api.db.config import connection_params
from api.db.load_json import load_document
from api.search.engine import search
from api.search.verify import verify
from api.web.app import create_app
from api.web.settings import Settings

pytestmark = pytest.mark.postgres

QUOTE_PAGE_2 = "Texto limpio de la página 2 sobre la sociología reflexiva y la evaluación."


@pytest.fixture
def loaded(migrated_db, make_document, ocr_document):
    with psycopg.connect(migrated_db) as conn:
        load_document(conn, ocr_document(make_document, review_page=2))
    return migrated_db


def test_search_marks_the_pages_with_ocr_to_review(loaded):
    with psycopg.connect(loaded) as conn:
        result = search(conn, "sociología", approximate=False)
    flags = {p.pdf_page: p.ocr_review for hit in result.hits for p in hit.pages}
    assert flags == {1: False, 2: True, 3: False}
    # La marca es del texto, no del número: la página impresa sigue siendo segura.
    page2 = next(p for hit in result.hits for p in hit.pages if p.pdf_page == 2)
    assert page2.is_sure


def test_the_verifier_marks_the_pages_with_ocr_to_review(loaded):
    with psycopg.connect(loaded) as conn:
        result = verify(conn, QUOTE_PAGE_2)
    assert result.matches
    assert [p.ocr_review for p in result.matches[0].pages] == [True]


def test_the_api_sends_the_mark(loaded):
    with psycopg.connect(loaded) as conn:
        create_user(conn, "investigador", "clave de prueba larga")
        token = login(conn, "investigador", "clave de prueba larga").token
    client = TestClient(create_app(Settings(database=connection_params(loaded))))
    headers = {"Authorization": f"Bearer {token}"}
    with client:
        found = client.get("/search", params={"q": "sociología", "approximate": "false"}, headers=headers).json()
        checked = client.post("/verify", json={"quote": QUOTE_PAGE_2}, headers=headers).json()
    pages = {p["pdf_page"]: p["ocr_review"] for hit in found["hits"] for p in hit["pages"]}
    assert pages == {1: False, 2: True, 3: False}
    assert [p["ocr_review"] for p in checked["matches"][0]["pages"]] == [True]


def _chunk_with(conn, needle):
    return conn.execute("SELECT id, text FROM chunks WHERE strpos(text, %s) > 0 ORDER BY chunk_index LIMIT 1",
                        (needle,)).fetchone()  # fmt: skip


def test_locating_an_excerpt_on_a_page_with_ocr_to_review_warns(loaded):
    from api.evidences import locate_in_chunk

    with psycopg.connect(loaded) as conn:
        chunk_id, _ = _chunk_with(conn, QUOTE_PAGE_2)
        located = locate_in_chunk(conn, chunk_id, QUOTE_PAGE_2)
    assert [p.ocr_review for p in located.excerpt.pages] == [True]
    assert any("OCR por verificar" in w and "PDF 2" in w for w in located.warnings)


def test_locating_an_excerpt_on_a_clean_page_does_not_warn(loaded):
    from api.evidences import locate_in_chunk

    quote = "Texto limpio de la página 1"
    with psycopg.connect(loaded) as conn:
        chunk_id, _ = _chunk_with(conn, quote)
        located = locate_in_chunk(conn, chunk_id, quote)
    assert not any("OCR" in w for w in located.warnings)
