"""Programa del PC del cliente (CLAUDE.md §20, tarea 1): entrada, token propio, versión mínima,
ficha en la subida, aviso de PDF ya subido, DOC_ID que no se gasta y edición de la ficha."""

import gzip
import json
from datetime import timedelta

import psycopg
import pytest
from fastapi.testclient import TestClient

from api.auth import change_password, create_processor_token, create_user, list_tokens, login
from api.auth.accounts import DESKTOP_TOKEN_MAX
from api.db.config import connection_params
from api.storage import MemoryStore
from api.web.app import create_app
from api.web.settings import Settings

pytestmark = pytest.mark.postgres

PW = "clave de prueba larga"
SHA = "d" * 64
PDF = b"%PDF-1.4 un documento de prueba"
APP = {"X-App-Version": "0.5.0"}
GUIDE = "https://ejemplo.test/guia-del-programa"


@pytest.fixture
def env(migrated_db, make_document):
    with psycopg.connect(migrated_db) as conn:
        create_user(conn, "luis", PW)
        web = login(conn, "luis", PW).token
        _, proc = create_processor_token(conn, "luis")
    store = MemoryStore()
    settings = Settings(database=connection_params(migrated_db), desktop_min_version="0.5.0", desktop_guide_url=GUIDE)
    client = TestClient(create_app(settings, store=store))
    data = make_document(sha256=SHA, doc_id=None, n_pages=2)
    data["document"]["source_file"] = "acta del congreso.pdf"
    gz = gzip.compress(json.dumps(data).encode())
    with client:
        yield {"url": migrated_db, "client": client, "store": store, "web": web, "proc": proc,
               "data": data, "gz": gz}  # fmt: skip


def _auth(token, version=True):
    return {"Authorization": f"Bearer {token}", **(APP if version else {})}


def _rows(env, sql, params=None):
    with psycopg.connect(env["url"]) as conn:
        return conn.execute(sql, params).fetchall()


def _desktop_login(env, password=PW, headers=APP, device="PC de Luis"):
    return env["client"].post("/auth/desktop/login", headers=headers,
                              json={"username": "luis", "password": password, "device_name": device})  # fmt: skip


def _desktop_token(env):
    r = _desktop_login(env)
    assert r.status_code == 200, r.text
    return r.json()["token"]


def _start(env, token, **extra):
    body = {"sha256": SHA, "source_file": "acta del congreso.pdf", "pdf_size": len(PDF),
            "json_size": len(env["gz"]), **extra}  # fmt: skip
    return env["client"].post("/uploads", json=body, headers=_auth(token))


def _put_files(env, started):
    files = started["files"]
    env["store"].accept_put(files["pdf"]["url"], PDF, files["pdf"]["content_type"])
    env["store"].accept_put(files["json"]["url"], env["gz"], files["json"]["content_type"])


def _complete(env, token, data=None, **params):
    params = {"pdf_size": len(PDF), "json_size": len(env["gz"]), **params}
    return env["client"].post(f"/uploads/{SHA}/complete", params=params, json=data or env["data"],
                              headers=_auth(token))  # fmt: skip


def _upload(env, token, data=None):
    _put_files(env, _start(env, token).json())
    return _complete(env, token, data=data)


# --- Entrada del programa ------------------------------------------------------------------------


def test_desktop_login_gives_a_token_that_expires_in_90_days(env):
    r = _desktop_login(env)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["token_type"] == "Bearer" and body["user"]["username"] == "luis"
    assert DESKTOP_TOKEN_MAX == timedelta(days=90)
    (kind, label, days) = _rows(
        env, "SELECT kind, label, extract(day FROM expires_at - created_at) FROM admin.sessions ORDER BY id DESC LIMIT 1"
    )[0]
    assert (kind, label, int(days)) == ("desktop", "PC de Luis", 90)
    me = env["client"].get("/auth/me", headers=_auth(body["token"])).json()
    assert me["session"]["kind"] == "desktop" and me["session"]["expires_at"] == body["expires_at"]
    log = _rows(env, "SELECT action, detail->>'tipo', detail->>'equipo' FROM admin.audit_log WHERE action = 'login' "
                     "ORDER BY id DESC LIMIT 1")  # fmt: skip
    assert log == [("login", "desktop", "PC de Luis")]


def test_desktop_token_only_serves_to_upload(env):
    token = _desktop_token(env)
    for method, path in [("get", "/search?q=calidad"), ("get", "/documents"), ("get", "/evidences"),
                         ("get", "/lists"), ("get", "/glossary"), ("post", "/verify")]:  # fmt: skip
        kwargs = {"json": {"quote": "una cita"}} if method == "post" else {}
        r = getattr(env["client"], method)(path, headers=_auth(token), **kwargs)
        assert r.status_code == 403, (path, r.status_code)
        assert "solo sirve para" in r.json()["error"]
    assert _start(env, token).json()["status"] == "upload"


def test_desktop_token_cannot_replace_a_document(env):
    token = _desktop_token(env)
    assert _upload(env, token).json()["status"] == "loaded"
    r = _start(env, token, replace=True)
    assert r.status_code == 403
    assert "no puede reemplazar" in r.json()["error"]
    r = _complete(env, token, replace="true")
    assert r.status_code == 403
    assert _rows(env, "SELECT count(*) FROM admin.audit_log WHERE action = 'document_replaced'") == [(0,)]


def test_failed_attempts_lock_the_desktop_login_too(env):
    for _ in range(5):
        assert _desktop_login(env, password="otra clave equivocada").status_code == 401
    blocked = _desktop_login(env)
    assert blocked.status_code == 429 and "Retry-After" in blocked.headers
    assert _rows(env, "SELECT count(*) FROM admin.audit_log WHERE action = 'login_failed'") == [(5,)]
    assert _rows(env, "SELECT count(*) FROM admin.audit_log WHERE action = 'login_blocked'") == [(1,)]
    # El bloqueo es por nombre de usuario: también vale para la entrada web.
    assert env["client"].post("/auth/login", json={"username": "luis", "password": PW}).status_code == 429


def test_expired_desktop_token_is_rejected(env):
    token = _desktop_token(env)
    with psycopg.connect(env["url"]) as conn:
        conn.execute("UPDATE admin.sessions SET expires_at = now() - interval '1 minute', "
                     "created_at = now() - interval '91 days' WHERE kind = 'desktop'")  # fmt: skip
    r = env["client"].get("/auth/me", headers=_auth(token))
    assert r.status_code == 401


def test_desktop_logout_revokes_the_token(env):
    token = _desktop_token(env)
    assert env["client"].post("/auth/logout", headers=_auth(token)).status_code == 204
    assert env["client"].get("/auth/me", headers=_auth(token)).status_code == 401
    assert _rows(env, "SELECT count(*) FROM admin.sessions WHERE kind = 'desktop' AND revoked_at IS NOT NULL") == [(1,)]
    assert _rows(env, "SELECT detail->>'tipo' FROM admin.audit_log WHERE action = 'logout'") == [("desktop",)]


def test_processor_token_still_cannot_log_out(env):
    assert env["client"].post("/auth/logout", headers=_auth(env["proc"])).status_code == 403


def test_changing_the_password_closes_desktop_tokens(env):
    token = _desktop_token(env)
    with psycopg.connect(env["url"]) as conn:
        change_password(conn, "luis", "una clave nueva y larga")
    assert env["client"].get("/auth/me", headers=_auth(token)).status_code == 401


def test_desktop_tokens_are_listed(env):
    _desktop_token(env)
    with psycopg.connect(env["url"]) as conn:
        kinds = [row[2] for row in list_tokens(conn, "luis")]
    assert "desktop" in kinds


def test_password_is_never_logged(env):
    _desktop_login(env)
    _desktop_login(env, password="otra clave equivocada")
    logged = json.dumps(_rows(env, "SELECT detail FROM admin.audit_log"), default=str)
    assert PW not in logged and "otra clave equivocada" not in logged


# --- Versión mínima ------------------------------------------------------------------------------


@pytest.mark.parametrize("headers", [{}, {"X-App-Version": "0.4.9"}, {"X-App-Version": "no-es-version"}])
def test_old_or_missing_version_is_rejected_at_login(env, headers):
    r = _desktop_login(env, headers=headers)
    assert r.status_code == 426
    message = r.json()["error"]
    assert "Hay una versión nueva del programa" in message and GUIDE in message
    assert _rows(env, "SELECT count(*) FROM admin.sessions WHERE kind = 'desktop'") == [(0,)]


def test_old_version_is_rejected_when_uploading(env):
    token = _desktop_token(env)
    r = env["client"].post("/uploads", headers={"Authorization": f"Bearer {token}", "X-App-Version": "0.4.0"},
                           json={"sha256": SHA, "source_file": "a.pdf", "pdf_size": 1, "json_size": 1})  # fmt: skip
    assert r.status_code == 426 and GUIDE in r.json()["error"]


def test_newer_version_is_accepted(env):
    r = _desktop_login(env, headers={"X-App-Version": "0.10.0"})
    assert r.status_code == 200


def test_processor_token_does_not_need_a_version(env):
    r = env["client"].post("/uploads", headers=_auth(env["proc"], version=False),
                           json={"sha256": SHA, "source_file": "a.pdf", "pdf_size": 1, "json_size": 1})  # fmt: skip
    assert r.status_code == 200


# --- PDF ya subido, ficha y DOC_ID ---------------------------------------------------------------


def test_check_before_processing_says_if_the_pdf_is_already_loaded(env):
    token = _desktop_token(env)
    new = env["client"].get(f"/uploads/{SHA}", headers=_auth(token))
    assert new.status_code == 200 and new.json() == {"status": "new"}
    _upload(env, token)
    loaded = env["client"].get(f"/uploads/{SHA}", headers=_auth(token)).json()
    assert loaded["status"] == "already_loaded" and loaded["doc_id"] == "DOC-064"
    assert "--reemplazar" not in loaded["message"] and "DOC-064" in loaded["message"]


def test_check_needs_a_valid_hash(env):
    token = _desktop_token(env)
    assert env["client"].get("/uploads/no-es-una-huella", headers=_auth(token)).status_code == 422


def test_upload_saves_the_document_form(env):
    token = _desktop_token(env)
    data = {**env["data"], "metadata": {"title": "  Acta de la sesión del 12 de mayo  ", "authors": "Cámara de Representantes",
                                        "year_period": "1994", "institution": "", "unknown": "x"}}  # fmt: skip
    r = _upload(env, token, data=data)
    assert r.status_code == 400 and "unknown" in r.json()["error"]
    del data["metadata"]["unknown"]
    r = _complete(env, token, data=data)
    assert r.status_code == 200, r.text
    assert _rows(env, "SELECT title, authors, year_period, institution FROM documents") == [
        ("Acta de la sesión del 12 de mayo", "Cámara de Representantes", "1994", None)
    ]
    detail = _rows(env, "SELECT detail FROM admin.audit_log WHERE action = 'document_uploaded'")[0][0]
    assert detail["via"] == "desktop" and detail["ficha"] == ["title", "authors", "year_period"]
    assert "Acta" not in json.dumps(detail)


def test_form_fields_have_limits(env):
    token = _desktop_token(env)
    data = {**env["data"], "metadata": {"title": "x" * 1001}}
    r = _upload(env, token, data=data)
    assert r.status_code == 400 and "título" in r.json()["error"]
    data["metadata"] = {"title": 12}
    assert _complete(env, token, data=data).status_code == 400
    assert _rows(env, "SELECT count(*) FROM documents") == [(0,)]


def test_failed_load_does_not_spend_a_doc_id(env):
    token = _desktop_token(env)
    broken = json.loads(json.dumps(env["data"]))
    broken["pages"] = broken["pages"][:1]  # dice 2 páginas y trae 1
    _put_files(env, _start(env, token).json())
    assert _complete(env, token, data=broken).status_code == 400
    assert _rows(env, "SELECT last_value FROM id_counters WHERE kind = 'DOC'") == [(63,)]
    retry = _complete(env, token)
    assert retry.json()["doc_id"] == "DOC-064"
    # Un reintento después de una subida que sí terminó (p. ej., se cortó la respuesta) da el mismo DOC_ID.
    again = _complete(env, token)
    assert again.json()["status"] == "already_loaded" and again.json()["doc_id"] == "DOC-064"
    assert _rows(env, "SELECT last_value FROM id_counters WHERE kind = 'DOC'") == [(64,)]


# --- Editar la ficha desde la web ----------------------------------------------------------------


def _loaded_doc(env):
    _upload(env, env["proc"])
    return "DOC-064"


def test_edit_the_form_from_the_web(env):
    doc = _loaded_doc(env)
    r = env["client"].patch(f"/documents/{doc.lower()}", headers=_auth(env["web"], version=False),
                            json={"title": "El oficio de sociólogo", "authors": "Bourdieu, Chamboredon y Passeron"})  # fmt: skip
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["document"]["title"] == "El oficio de sociólogo"
    assert body["changed"] == ["title", "authors"]
    r = env["client"].patch(f"/documents/{doc}", headers=_auth(env["web"], version=False), json={"authors": "  "})
    assert r.json()["document"]["authors"] is None
    log = _rows(env, "SELECT username, detail FROM admin.audit_log WHERE action = 'document_edited' ORDER BY id")
    assert [(u, d["doc_id"], d["campos"]) for u, d in log] == [
        ("luis", "DOC-064", ["title", "authors"]),
        ("luis", "DOC-064", ["authors"]),
    ]
    assert "sociólogo" not in json.dumps([d for _, d in log])


def test_edit_without_changes_records_nothing(env):
    doc = _loaded_doc(env)
    env["client"].patch(f"/documents/{doc}", headers=_auth(env["web"], version=False), json={"title": "Uno"})
    r = env["client"].patch(f"/documents/{doc}", headers=_auth(env["web"], version=False), json={"title": "Uno"})
    assert r.status_code == 200 and r.json()["changed"] == []
    assert _rows(env, "SELECT count(*) FROM admin.audit_log WHERE action = 'document_edited'") == [(1,)]


def test_edit_errors(env):
    doc = _loaded_doc(env)
    headers = _auth(env["web"], version=False)
    assert env["client"].patch("/documents/DOC-999", headers=headers, json={"title": "x"}).status_code == 404
    assert env["client"].patch(f"/documents/{doc}", headers=headers, json={}).status_code == 400
    assert env["client"].patch(f"/documents/{doc}", headers=headers, json={"sha256": "x"}).status_code == 422
    assert env["client"].patch(f"/documents/{doc}", headers=headers, json={"title": "x" * 1001}).status_code == 422
    assert env["client"].patch(f"/documents/{doc}", headers=_auth(env["proc"]), json={"title": "x"}).status_code == 403
    token = _desktop_token(env)
    assert env["client"].patch(f"/documents/{doc}", headers=_auth(token), json={"title": "x"}).status_code == 403
    assert env["client"].patch(f"/documents/{doc}", json={"title": "x"}).status_code == 401
