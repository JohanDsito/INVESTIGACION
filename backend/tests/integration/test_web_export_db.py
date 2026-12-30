"""Rutas de «Exportar a mi matriz» (Paso 5, CLAUDE.md §23)."""

import io

import psycopg
import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from api import export as ex
from api.auth import create_processor_token, create_user, login
from api.db.config import connection_params
from api.db.load_json import load_document
from api.web.app import create_app
from api.web.export import XLSX_TYPE
from api.web.settings import Settings

pytestmark = pytest.mark.postgres

PW = "clave de prueba larga"
EXCERPT = "sobre la sociología reflexiva"
ROUTES = [("get", "/export/matrix", None), ("post", "/export/matrix/file", {}),
          ("post", "/export/matrix/confirm", {}), ("post", "/export/matrix/discards/ack", {"items": []})]  # fmt: skip


@pytest.fixture
def setup(migrated_db, make_document):
    with psycopg.connect(migrated_db) as conn:
        load_document(conn, make_document())  # DOC-900, escrito a mano: ya está en la matriz
        load_document(conn, make_document(sha256="b" * 64, doc_id=None))  # DOC-901, nuevo
        conn.execute("UPDATE documents SET title = 'Informe nuevo' WHERE doc_id = 'DOC-901'")
        create_user(conn, "investigador", PW)
        token = login(conn, "investigador", PW).token
        _, proc = create_processor_token(conn, "investigador")
    client = TestClient(create_app(Settings(database=connection_params(migrated_db)), store=None))
    with client:
        yield client, migrated_db, token, proc


def _h(token):
    return {"Authorization": f"Bearer {token}"}


def _save(client, token, **fields):
    r = client.post("/evidences", json={"doc_id": "DOC-900", "chunk_index": 1, "excerpt": EXCERPT,
                                        "fields": fields}, headers=_h(token))  # fmt: skip
    assert r.status_code == 201, r.text
    return r.json()["evidence"]["evid_id"]


def _summary(client, token):
    r = client.get("/export/matrix", headers=_h(token))
    assert r.status_code == 200, r.text
    return r.json()


def _audit(url, action):
    with psycopg.connect(url) as conn:
        return [d for (d,) in conn.execute(
            "SELECT detail FROM admin.audit_log WHERE action = %s ORDER BY id", (action,))]  # fmt: skip


@pytest.mark.parametrize("method, path, body", ROUTES)
def test_routes_need_a_web_session(setup, method, path, body):
    client, _, _, proc = setup
    kwargs = {} if body is None else {"json": body}
    assert getattr(client, method)(path, **kwargs).status_code == 401
    assert getattr(client, method)(path, headers=_h(proc), **kwargs).status_code == 403


def test_summary_lists_new_documents_first_and_new_evidences(setup):
    client, _, token, _ = setup
    evid = _save(client, token, claim="Sustenta HP-01")
    s = _summary(client, token)
    assert [d["doc_id"] for d in s["documents"]] == ["DOC-901"]  # DOC-900 ya está en la matriz
    assert [e["evid_id"] for e in s["new"]] == [evid] and s["changed"] == [] and s["discarded"] == []
    assert s["snapshot"]["documents"][0]["doc_id"] == "DOC-901"
    assert s["snapshot"]["evidences"][0]["evid_id"] == evid
    assert s["rows"]["sheet09_limit"] == 803 and s["rows"]["sheet01_limit"] == 500
    assert s["rows"]["sheet09_last"] == 4  # EVID-001 → fila 4


def test_a_new_document_without_title_gives_a_warning(setup):
    client, url, token, _ = setup
    with psycopg.connect(url) as conn:
        conn.execute("UPDATE documents SET title = NULL WHERE doc_id = 'DOC-901'")
    assert any("DOC-901 no tiene título" in w for w in _summary(client, token)["warnings"])


def test_downloading_gives_the_file_and_marks_nothing(setup):
    client, url, token, _ = setup
    evid = _save(client, token, notes="=ojo con esta")
    s = _summary(client, token)
    r = client.post("/export/matrix/file", json=s["snapshot"], headers=_h(token))
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == XLSX_TYPE
    assert r.headers["content-disposition"].startswith('attachment; filename="para_mi_matriz_')
    wb = load_workbook(io.BytesIO(r.content))
    row = [c.value for c in wb[ex.SHEET_09_NEW][2]]
    assert row[0] == evid and row[1] == "DOC-900" and row[2] is None and row[16] == "=ojo con esta"
    assert wb[ex.SHEET_09_NEW]["Q2"].data_type == "s"
    assert [c.value for c in wb[ex.SHEET_01][2]][:4] == ["DOC-901", None, None, "Informe nuevo"]
    # Descargar no marca nada.
    assert [e["evid_id"] for e in _summary(client, token)["new"]] == [evid]
    (detail,) = _audit(url, "matrix_exported")
    assert detail["evidencias"] == [evid] and detail["fichas"] == ["DOC-901"]
    assert EXCERPT not in str(detail) and "ojo" not in str(detail)


def test_the_file_is_refused_if_something_changed_since_the_screen(setup):
    client, _, token, _ = setup
    evid = _save(client, token)
    s = _summary(client, token)
    assert client.patch(f"/evidences/{evid}", json={"claim": "Cambió"}, headers=_h(token)).status_code == 200
    r = client.post("/export/matrix/file", json=s["snapshot"], headers=_h(token))
    assert r.status_code == 409 and evid in r.json()["error"] and "actualiza la lista" in r.json()["error"]


def test_nothing_to_export_is_a_400(setup):
    client, _, token, _ = setup
    for path in ("/export/matrix/file", "/export/matrix/confirm"):
        r = client.post(path, json={"evidences": [], "documents": []}, headers=_h(token))
        assert r.status_code == 400 and r.json()["error"]


def test_confirm_marks_only_what_did_not_change_after_the_download(setup):
    client, url, token, _ = setup
    first, second = _save(client, token), _save(client, token)
    s = _summary(client, token)
    client.post("/export/matrix/file", json=s["snapshot"], headers=_h(token))
    client.patch(f"/evidences/{second}", json={"claim": "Editada tras descargar"}, headers=_h(token))
    r = client.post("/export/matrix/confirm", json=s["snapshot"], headers=_h(token))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["evidences"] == [first] and body["documents"] == ["DOC-901"] and body["skipped"] == [second]
    assert second in body["warnings"][0]
    after = _summary(client, token)
    assert [e["evid_id"] for e in after["new"]] == [second] and after["documents"] == []
    (detail,) = _audit(url, "matrix_pasted")
    assert detail == {"evidencias": [first], "fichas": ["DOC-901"], "sin_marcar": [second]}
    # Confirmar dos veces no vuelve a marcar.
    again = client.post("/export/matrix/confirm", json=s["snapshot"], headers=_h(token)).json()
    assert again["evidences"] == [] and again["documents"] == []


def test_an_exported_evidence_edited_later_is_listed_as_changed(setup):
    client, _, token, _ = setup
    evid = _save(client, token)
    client.post("/export/matrix/confirm", json=_summary(client, token)["snapshot"], headers=_h(token))
    assert _summary(client, token)["new"] == []
    client.patch(f"/evidences/{evid}", json={"verification_status": "Verificada"}, headers=_h(token))
    s = _summary(client, token)
    assert [e["evid_id"] for e in s["changed"]] == [evid] and s["new"] == []
    r = client.post("/export/matrix/file", json=s["snapshot"], headers=_h(token))
    wb = load_workbook(io.BytesIO(r.content))
    assert wb[ex.SHEET_09_CHANGED]["A2"].value == evid and wb[ex.SHEET_09_NEW]["A2"].value is None
    client.post("/export/matrix/confirm", json=s["snapshot"], headers=_h(token))
    assert _summary(client, token)["changed"] == []


def test_a_discarded_exported_evidence_warns_until_acknowledged(setup):
    client, url, token, _ = setup
    evid, never_exported = _save(client, token), None
    client.post("/export/matrix/confirm", json=_summary(client, token)["snapshot"], headers=_h(token))
    never_exported = _save(client, token)
    for e in (evid, never_exported):
        assert client.post(f"/evidences/{e}/discard", json={"reason": "Repetida"}, headers=_h(token)).status_code == 200
    s = _summary(client, token)
    assert [d["evid_id"] for d in s["discarded"]] == [evid]  # la que nunca se exportó no avisa
    assert s["discarded"][0]["discard_reason"] == "Repetida"
    items = [{"evid_id": d["evid_id"], "discarded_at": d["discarded_at"]} for d in s["discarded"]]
    r = client.post("/export/matrix/discards/ack", json={"items": items}, headers=_h(token))
    assert r.status_code == 200 and r.json()["acknowledged"] == [evid]
    assert _summary(client, token)["discarded"] == []
    (detail,) = _audit(url, "matrix_discards_acknowledged")
    assert detail == {"evidencias": [evid], "sin_marcar": []} and "Repetida" not in str(detail)


def test_an_acknowledgement_with_an_old_discard_date_is_not_applied(setup):
    client, _, token, _ = setup
    evid = _save(client, token)
    client.post("/export/matrix/confirm", json=_summary(client, token)["snapshot"], headers=_h(token))
    client.post(f"/evidences/{evid}/discard", json={"reason": "Repetida"}, headers=_h(token))
    old = _summary(client, token)["discarded"][0]["discarded_at"]
    client.post(f"/evidences/{evid}/restore", json={}, headers=_h(token))
    client.post(f"/evidences/{evid}/discard", json={"reason": "Otra vez"}, headers=_h(token))
    r = client.post("/export/matrix/discards/ack", json={"items": [{"evid_id": evid, "discarded_at": old}]},
                    headers=_h(token))  # fmt: skip
    assert r.json()["acknowledged"] == [] and r.json()["skipped"] == [evid]
    assert [d["evid_id"] for d in _summary(client, token)["discarded"]] == [evid]
