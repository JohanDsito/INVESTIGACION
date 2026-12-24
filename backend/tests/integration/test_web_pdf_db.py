"""Enlace firmado al PDF: ``GET /documents/{doc_id}/pdf`` (Paso API, tarea 5; CLAUDE.md §15).

Con el almacén en memoria (:class:`api.storage.MemoryStore`): el proveedor real está por decidir.
"""

import logging
import time
from urllib.parse import parse_qs, urlsplit

import psycopg
import pytest
from fastapi.testclient import TestClient

from api.auth import create_processor_token, create_user, login
from api.db.config import connection_params
from api.db.load_json import load_document
from api.storage import MemoryStore, pdf_key
from api.web.app import create_app
from api.web.settings import Settings

pytestmark = pytest.mark.postgres

PW = "clave de prueba larga"


@pytest.fixture
def setup(migrated_db, make_document):
    with psycopg.connect(migrated_db) as conn:
        with_pdf = make_document(sha256="a" * 64, doc_id="DOC-100", n_pages=1)
        with_pdf["document"]["source_file"] = "Educación rural 1994.pdf"
        load_document(conn, with_pdf)
        load_document(conn, make_document(sha256="b" * 64, doc_id="DOC-101", n_pages=1))
        conn.execute("UPDATE documents SET r2_pdf_key = %s WHERE doc_id = 'DOC-100'", (pdf_key("a" * 64),))
        create_user(conn, "investigador", PW)
        token = login(conn, "investigador", PW).token
        _, proc = create_processor_token(conn, "investigador")
    store = MemoryStore()
    put = store.presigned_put(pdf_key("a" * 64), expires_in=60, content_type="application/pdf")
    store.accept_put(put, b"%PDF-1.4 documento de prueba", "application/pdf")
    return migrated_db, token, proc, store


def _client(url, store):
    return TestClient(create_app(Settings(database=connection_params(url)), store=store))


def _audit(url):
    with psycopg.connect(url) as conn:
        return conn.execute(
            "SELECT username, action, origin, detail FROM admin.audit_log WHERE action = 'pdf_link' ORDER BY id"
        ).fetchall()


def test_pdf_link_needs_a_web_session(setup):
    url, _, proc, store = setup
    with _client(url, store) as client:
        assert client.get("/documents/DOC-100/pdf").status_code == 401
        r = client.get("/documents/DOC-100/pdf", headers={"Authorization": f"Bearer {proc}"})
        assert r.status_code == 403
    assert _audit(url) == []


def test_pdf_link_is_signed_expires_in_300_seconds_and_opens_the_pdf(setup):
    url, token, _, store = setup
    with _client(url, store) as client:
        r = client.get("/documents/doc-100/pdf", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    body = r.json()
    assert body["doc_id"] == "DOC-100" and body["filename"] == "Educación rural 1994.pdf"
    assert body["expires_in"] == 300
    query = parse_qs(urlsplit(body["url"]).query)
    assert int(query["expires"][0]) - 300 <= int(time.time()) <= int(query["expires"][0])
    data, headers = store.read(body["url"])
    assert data == b"%PDF-1.4 documento de prueba"
    assert headers["Content-Disposition"].startswith('inline; filename="Educacion rural 1994.pdf"')


def test_who_asked_for_the_link_is_recorded_without_the_link(setup):
    url, token, _, store = setup
    with _client(url, store) as client:
        link = client.get("/documents/DOC-100/pdf", headers={"Authorization": f"Bearer {token}"}).json()["url"]
    rows = _audit(url)
    assert rows == [("investigador", "pdf_link", "api", {"doc_id": "DOC-100"})]
    signature = parse_qs(urlsplit(link).query)["signature"][0]
    with psycopg.connect(url) as conn:
        dump = str(conn.execute("SELECT array_agg(a::text) FROM admin.audit_log a").fetchone()[0])
    assert signature not in dump and "memory://" not in dump


def test_pdf_link_errors(setup):
    url, token, _, store = setup
    auth = {"Authorization": f"Bearer {token}"}
    with _client(url, store) as client:
        missing = client.get("/documents/DOC-999/pdf", headers=auth)
        assert missing.status_code == 404 and missing.json() == {"error": "No existe el documento DOC-999."}
        no_pdf = client.get("/documents/DOC-101/pdf", headers=auth)
        assert no_pdf.status_code == 404
        assert no_pdf.json() == {"error": "El PDF de DOC-101 no está guardado en el almacenamiento."}
    with _client(url, None) as client:
        r = client.get("/documents/DOC-100/pdf", headers=auth)
        assert r.status_code == 503
        assert r.json() == {"error": "El almacenamiento de los PDF no está configurado todavía."}
    assert _audit(url) == []  # solo se registra el enlace entregado


def test_the_link_does_not_reach_the_access_log(setup, caplog):
    url, token, _, store = setup
    caplog.set_level(logging.DEBUG)
    with _client(url, store) as client:
        link = client.get("/documents/DOC-100/pdf", headers={"Authorization": f"Bearer {token}"}).json()["url"]
    server = "\n".join(r.getMessage() for r in caplog.records if not r.name.startswith("httpx"))
    assert "GET /documents/DOC-100/pdf 200" in server
    assert parse_qs(urlsplit(link).query)["signature"][0] not in server
