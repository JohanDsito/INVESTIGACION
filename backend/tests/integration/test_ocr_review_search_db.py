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


# --- La marca en las evidencias: solo cuando es verdadera, en el historial ----------------------

from api.auth.accounts import create_user as _create_user  # noqa: E402
from api.evidences import Actor, get_evidence, save_from_chunk, save_from_quote  # noqa: E402

OCR_NOTE = "Guardada desde una página con OCR por verificar (PDF 2)"


def _researcher(conn):
    _create_user(conn, "investigadora", "clave de prueba larga")
    (user_id,) = conn.execute("SELECT id FROM admin.users WHERE username = 'investigadora'").fetchone()
    return Actor(user_id, "investigadora")


def _saved_detail(conn, evid_id):
    return conn.execute(
        "SELECT detail FROM admin.audit_log WHERE action = 'evidence_saved' AND detail->>'evid_id' = %s", (evid_id,)
    ).fetchone()[0]


def test_an_evidence_from_a_page_with_ocr_to_review_keeps_the_mark_in_its_history(loaded):
    with psycopg.connect(loaded) as conn:
        actor = _researcher(conn)
        chunk_id, _ = _chunk_with(conn, QUOTE_PAGE_2)
        ev = save_from_chunk(conn, actor, chunk_id, QUOTE_PAGE_2).evidence
        assert _saved_detail(conn, ev.evid_id)["ocr_review_pages"] == [2]
        full = get_evidence(conn, ev.evid_id, with_history=True)
    assert full.ocr_review_pages == (2,)
    saved = next(h for h in full.history if h.action == "saved")
    assert saved.detail == OCR_NOTE


def test_an_evidence_from_a_clean_page_stores_nothing(loaded):
    quote = "Texto limpio de la página 1"
    with psycopg.connect(loaded) as conn:
        actor = _researcher(conn)
        chunk_id, _ = _chunk_with(conn, quote)
        ev = save_from_chunk(conn, actor, chunk_id, quote).evidence
        assert "ocr_review_pages" not in _saved_detail(conn, ev.evid_id)
        full = get_evidence(conn, ev.evid_id, with_history=True)
    assert full.ocr_review_pages == ()
    assert next(h for h in full.history if h.action == "saved").detail is None


def test_an_evidence_from_the_verifier_keeps_the_mark_too(loaded):
    with psycopg.connect(loaded) as conn:
        actor = _researcher(conn)
        ev = save_from_quote(conn, actor, "DOC-900", QUOTE_PAGE_2, 2).evidence
        assert _saved_detail(conn, ev.evid_id)["ocr_review_pages"] == [2]


def test_the_api_shows_the_mark_in_the_detail_only_when_it_is_true(loaded):
    with psycopg.connect(loaded) as conn:
        create_user(conn, "investigador", "clave de prueba larga")
        token = login(conn, "investigador", "clave de prueba larga").token
    client = TestClient(create_app(Settings(database=connection_params(loaded))))
    headers = {"Authorization": f"Bearer {token}"}
    with client:
        found = client.get("/search", params={"q": "sociología", "approximate": "false"}, headers=headers).json()
        by_page = {h["pages"][0]["pdf_page"]: h for h in found["hits"] if len(h["pages"]) == 1}
        saved = {}
        for n, excerpt in ((2, QUOTE_PAGE_2), (1, "Texto limpio de la página 1")):
            body = {"doc_id": "DOC-900", "chunk_index": by_page[n]["chunk_index"], "excerpt": excerpt, "fields": {}}
            r = client.post("/evidences", json=body, headers=headers)
            assert r.status_code == 201, r.text
            saved[n] = client.get(f"/evidences/{r.json()['evidence']['evid_id']}", headers=headers).json()
    assert saved[2]["ocr_review_pages"] == [2]
    assert any(h["action"] == "saved" and h["detail"] == OCR_NOTE for h in saved[2]["history"])
    assert "ocr_review_pages" not in saved[1]
