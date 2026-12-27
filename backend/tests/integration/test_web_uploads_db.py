"""Subida de documentos por la API (Paso API, tarea 6; CLAUDE.md §15), con el almacén en memoria."""

import gzip
import json

import psycopg
import pytest
from fastapi.testclient import TestClient

from api.auth import create_processor_token, create_user, login
from api.db.config import connection_params
from api.storage import JSON_TYPE, PDF_TYPE, MemoryStore, json_key, pdf_key
from api.web.app import create_app
from api.web.settings import Settings

pytestmark = pytest.mark.postgres

PW = "clave de prueba larga"
SHA = "c" * 64
PDF = b"%PDF-1.4 un documento de prueba"


@pytest.fixture
def env(migrated_db, make_document):
    with psycopg.connect(migrated_db) as conn:
        create_user(conn, "investigador", PW)
        web = login(conn, "investigador", PW).token
        _, proc = create_processor_token(conn, "investigador")
    store = MemoryStore()
    client = TestClient(create_app(Settings(database=connection_params(migrated_db)), store=store))
    data = make_document(sha256=SHA, doc_id=None, n_pages=2)
    data["document"]["source_file"] = "libro de prueba.pdf"
    gz = gzip.compress(json.dumps(data).encode())
    with client:
        yield {"url": migrated_db, "client": client, "store": store, "web": web, "proc": proc,
               "data": data, "gz": gz}  # fmt: skip


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def _start(env, token=None, **extra):
    body = {"sha256": SHA, "source_file": "libro de prueba.pdf", "pdf_size": len(PDF),
            "json_size": len(env["gz"]), **extra}  # fmt: skip
    return env["client"].post("/uploads", json=body, headers=_auth(token or env["proc"]))


def _put_files(env, started):
    files = started["files"]
    env["store"].accept_put(files["pdf"]["url"], PDF, files["pdf"]["content_type"])
    env["store"].accept_put(files["json"]["url"], env["gz"], files["json"]["content_type"])


def _complete(env, token=None, data=None, **params):
    params = {"pdf_size": len(PDF), "json_size": len(env["gz"]), **params}
    return env["client"].post(f"/uploads/{SHA}/complete", params=params, json=data or env["data"],
                              headers=_auth(token or env["proc"]))  # fmt: skip


def _rows(env, sql):
    with psycopg.connect(env["url"]) as conn:
        return conn.execute(sql).fetchall()


def _uploads_in_log(env):
    return _rows(env, "SELECT username, action, origin, detail->>'doc_id', detail->>'via' FROM admin.audit_log "
                      "WHERE action LIKE 'document_%' ORDER BY id")  # fmt: skip


def test_upload_with_the_processor_token(env):
    started = _start(env).json()
    assert started["status"] == "upload" and started["expires_in"] == 3600
    assert started["files"]["pdf"]["key"] == pdf_key(SHA) and started["files"]["pdf"]["content_type"] == PDF_TYPE
    assert started["files"]["json"]["key"] == json_key(SHA) and started["files"]["json"]["content_type"] == JSON_TYPE
    _put_files(env, started)

    r = _complete(env)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "loaded" and body["doc_id"] == "DOC-064" and body["doc_id_assigned"] is True
    assert (body["pages"], body["chunks"]) == (2, len(env["data"]["chunks"]))
    assert body["storage"]["warning"] is False
    assert any("DOC-064 lo asignó el sistema" in w for w in body["warnings"])
    assert _rows(env, "SELECT doc_id, r2_pdf_key, r2_json_key FROM documents") == [("DOC-064", pdf_key(SHA), json_key(SHA))]
    assert _uploads_in_log(env) == [("investigador", "document_uploaded", "api", "DOC-064", "processor")]


def test_repeating_the_upload_does_not_duplicate_anything(env):
    _put_files(env, _start(env).json())
    assert _complete(env).json()["status"] == "loaded"
    again = _start(env).json()
    assert again["status"] == "already_loaded" and again["doc_id"] == "DOC-064"
    assert "--reemplazar" in again["message"] and "files" not in again
    assert _complete(env).json()["status"] == "already_loaded"  # p. ej., un reintento tras un corte
    assert _rows(env, "SELECT count(*) FROM documents") == [(1,)]
    assert len(_uploads_in_log(env)) == 1


def test_replace_keeps_the_doc_id_and_is_recorded(env):
    _put_files(env, _start(env).json())
    _complete(env, doc_id="doc-007")
    started = _start(env, replace=True).json()
    assert started["status"] == "upload" and started["doc_id"] == "DOC-007"
    _put_files(env, started)
    body = _complete(env, token=env["web"], replace="true").json()
    assert body["status"] == "replaced" and body["doc_id"] == "DOC-007" and body["doc_id_assigned"] is False
    assert [row[1:5] for row in _uploads_in_log(env)] == [
        ("document_uploaded", "api", "DOC-007", "processor"),
        ("document_replaced", "api", "DOC-007", "web"),
    ]


def test_files_must_be_complete_before_loading(env):
    started = _start(env).json()
    missing = _complete(env)
    assert missing.status_code == 409
    assert missing.json() == {"error": "El PDF no está en el almacenamiento. Vuelve a ejecutar la subida."}
    env["store"].accept_put(started["files"]["pdf"]["url"], PDF[:5], PDF_TYPE)
    short = _complete(env)
    assert short.status_code == 409 and "incompleto" in short.json()["error"]
    env["store"].accept_put(started["files"]["pdf"]["url"], PDF, PDF_TYPE)
    no_json = _complete(env)
    assert no_json.status_code == 409 and no_json.json()["error"].startswith("El JSON completo no está")
    assert _rows(env, "SELECT count(*) FROM documents") == [(0,)]


def test_json_must_belong_to_the_pdf_and_be_valid(env):
    _put_files(env, _start(env).json())
    other = json.loads(json.dumps(env["data"]))
    other["document"]["sha256"] = "d" * 64
    r = _complete(env, data=other)
    assert r.status_code == 400 and "sha256" in r.json()["error"]
    broken = json.loads(json.dumps(env["data"]))
    broken["pages"] = broken["pages"][:1]
    r = _complete(env, data=broken)
    assert r.status_code == 400 and r.json()["error"].startswith("El JSON no es válido")
    bad_id = _complete(env, doc_id="64")
    assert bad_id.status_code == 400 and "DOC_ID mal formado" in bad_id.json()["error"]
    assert _rows(env, "SELECT count(*) FROM documents") == [(0,)]
    assert _uploads_in_log(env) == []


def _use_document(env, data):
    env["data"], env["gz"] = data, gzip.compress(json.dumps(data).encode())


def test_schema_1_1_with_a_failed_page_is_accepted(env, make_document, unreadable_page):
    """JSON 1.1 del procesador 0.2.0: una página fallida (sin texto, por verificar) se carga."""
    _use_document(env, unreadable_page(make_document(sha256=SHA, doc_id=None), "none"))
    _put_files(env, _start(env).json())
    r = _complete(env)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "loaded"
    assert _rows(env, "SELECT pdf_page, text_source, text_layer_status, printed_page, printed_needs_review, clean_text "
                      "FROM pages WHERE pdf_page = 3") == [(3, "none", "unreadable", None, True, "")]  # fmt: skip


def test_an_unknown_schema_version_is_rejected_with_a_clear_message(env):
    data = json.loads(json.dumps(env["data"]))
    data["schema_version"] = "9.9"
    _use_document(env, data)
    _put_files(env, _start(env).json())
    r = _complete(env)
    assert r.status_code == 400
    error = r.json()["error"]
    assert error.startswith("El JSON no es válido")
    assert "versión '9.9' no soportada (soportadas: 1.0, 1.1, 1.2, 1.3)" in error
    assert _rows(env, "SELECT count(*) FROM documents") == [(0,)]
    assert _uploads_in_log(env) == []


def test_upload_needs_a_session_and_storage(env, migrated_db):
    client = env["client"]
    assert client.post("/uploads", json={}).status_code == 401
    assert client.post(f"/uploads/{SHA}/complete", json={}).status_code == 401
    with TestClient(create_app(Settings(database=connection_params(migrated_db)), store=None)) as bare:
        r = bare.post("/uploads", headers=_auth(env["proc"]), json={
            "sha256": SHA, "source_file": "x.pdf", "pdf_size": 1, "json_size": 1})  # fmt: skip
        assert r.status_code == 503 and "no está configurado" in r.json()["error"]


def test_space_warning_after_loading(env):
    with psycopg.connect(env["url"]) as conn:
        conn.execute("UPDATE admin.storage_settings SET limit_bytes = 1000000")
    _put_files(env, _start(env).json())
    body = _complete(env).json()
    assert body["storage"]["warning"] is True
    assert any("pasó el 80 % del límite" in w for w in body["warnings"])
