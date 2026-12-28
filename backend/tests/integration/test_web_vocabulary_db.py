"""Rutas de la pestaña «Vocabulario» (CLAUDE.md §19, tarea 4). Grupos y términos inventados."""

import psycopg
import pytest
from fastapi.testclient import TestClient

from api.auth import create_processor_token, create_user, login
from api.db.config import connection_params
from api.glossary import SeedEntry, load_seed
from api.web.app import create_app
from api.web.settings import Settings

pytestmark = pytest.mark.postgres

PW = "clave de prueba larga"

ROUTES = [
    ("get", "/glossary"), ("post", "/glossary"), ("patch", "/glossary/1"), ("post", "/glossary/1/confirm"),
    ("delete", "/glossary/1"), ("get", "/synonyms"), ("post", "/synonyms"), ("patch", "/synonyms/1"),
    ("delete", "/synonyms/1"), ("post", "/synonyms/1/terms"), ("patch", "/synonyms/terms/1"),
    ("post", "/synonyms/terms/1/confirm"), ("delete", "/synonyms/terms/1"),
]  # fmt: skip


@pytest.fixture
def setup(migrated_db):
    with psycopg.connect(migrated_db) as conn:
        create_user(conn, "investigador", PW)
        token = login(conn, "investigador", PW).token
        _, proc = create_processor_token(conn, "investigador")
        load_seed(conn, [SeedEntry("calidad", "quality", None), SeedEntry("docente", "teacher", None)])
    app = create_app(Settings(database=connection_params(migrated_db)), store=None)
    with TestClient(app) as client:
        client.headers["Authorization"] = f"Bearer {token}"
        yield client, migrated_db, proc


def actions(db):
    with psycopg.connect(db) as conn:
        return conn.execute(
            "SELECT action, username, detail FROM admin.audit_log WHERE action LIKE 'glossary%%' "
            "OR action LIKE 'synonym%%' ORDER BY id"
        ).fetchall()


@pytest.mark.parametrize(("method", "path"), ROUTES)
def test_every_route_needs_a_web_session(setup, method, path):
    client, db, proc = setup
    no_session = TestClient(client.app)
    assert getattr(no_session, method)(path).status_code == 401
    assert getattr(no_session, method)(path, headers={"Authorization": f"Bearer {proc}"}).status_code == 403
    assert actions(db) == []


def test_glossary_list_add_edit_confirm_delete(setup):
    client, db, _ = setup
    body = client.get("/glossary").json()
    assert (body["count"], body["proposed"]) == (2, 2)
    first = body["entries"][0]
    assert {k: first[k] for k in ("term_es", "term_en", "status", "origin", "confirmed_by")} == {
        "term_es": "calidad", "term_en": "quality", "status": "proposed", "origin": "seed", "confirmed_by": None}  # fmt: skip

    confirmed = client.post(f"/glossary/{first['id']}/confirm").json()
    assert (confirmed["status"], confirmed["confirmed_by"]) == ("confirmed", "investigador")

    added = client.post("/glossary", json={"term_es": "gestión", "term_en": "management"}).json()
    assert (added["status"], added["origin"], added["confirmed_by"]) == ("confirmed", "user", "investigador")

    edited = client.patch(f"/glossary/{added['id']}", json={"term_en": "school management", "note": "x"}).json()
    assert (edited["term_en"], edited["note"]) == ("school management", "x") and edited["edited_at"]

    deleted = client.delete(f"/glossary/{added['id']}").json()
    assert deleted["deleted_at"]
    assert [e["term_es"] for e in client.get("/glossary").json()["entries"]] == ["calidad", "docente"]
    assert "gestión" in [e["term_es"] for e in client.get("/glossary", params={"deleted": True}).json()["entries"]]

    assert [(a[0], a[1]) for a in actions(db)] == [
        ("glossary_confirmed", "investigador"), ("glossary_added", "investigador"),
        ("glossary_edited", "investigador"), ("glossary_deleted", "investigador")]  # fmt: skip
    assert actions(db)[2][2] == {"id": added["id"], "fields": ["term_en", "note"]}  # sin los valores


def test_glossary_errors_are_in_spanish(setup):
    client, db, _ = setup
    r = client.post("/glossary", json={"term_es": "Calidad", "term_en": "QUALITY"})
    assert r.status_code == 400 and "ya está en el glosario" in r.json()["error"]
    r = client.post("/glossary", json={"term_es": "", "term_en": "x"})
    assert r.status_code == 400 and r.json()["error"] == "El término en español está vacío."
    r = client.patch("/glossary/1", json={"status": "confirmed"})
    assert r.status_code == 400 and "no se puede cambiar" in r.json()["error"]
    r = client.post("/glossary/9999/confirm")
    assert r.status_code == 404 and "No existe la entrada 9999" in r.json()["error"]
    assert client.patch("/glossary/1", json=["x"]).status_code == 422
    assert actions(db) == []


def test_glossary_changes_reach_the_translation(setup):
    """Una entrada agregada traduce; una borrada deja de traducir."""
    from api.glossary import active_entries
    from api.sources.translate import translate

    client, db, _ = setup
    added = client.post("/glossary", json={"term_es": "gestión escolar", "term_en": "school management"}).json()
    with psycopg.connect(db) as conn:
        assert translate("gestión escolar", active_entries(conn)).query == "school management"
    client.delete(f"/glossary/{added['id']}")
    with psycopg.connect(db) as conn:
        assert translate("gestión escolar", active_entries(conn)).query == ""


def test_synonyms_groups_and_terms(setup):
    client, db, _ = setup
    assert client.get("/synonyms").json() == {"count": 0, "include_deleted": False, "groups": []}
    g = client.post("/synonyms", json={"label": "Idea inventada", "terms": [{"term": "uno"}, {"term": "dos", "period": "1970"}]}).json()
    assert [(t["term"], t["period"], t["status"]) for t in g["terms"]] == [("uno", None, "confirmed"), ("dos", "1970", "confirmed")]
    t = client.post(f"/synonyms/{g['id']}/terms", json={"term": "tres"}).json()
    assert t["group_id"] == g["id"]
    assert client.patch(f"/synonyms/terms/{t['id']}", json={"note": "mía"}).json()["note"] == "mía"
    r = client.post(f"/synonyms/terms/{t['id']}/confirm")
    assert r.status_code == 400 and "ya está confirmado" in r.json()["error"]
    assert client.delete(f"/synonyms/terms/{t['id']}").json() == {"deleted": True, "id": t["id"]}
    assert client.patch(f"/synonyms/{g['id']}", json={"label": "Idea"}).json()["label"] == "Idea"
    listed = client.get("/synonyms").json()
    assert listed["count"] == 1 and [x["term"] for x in listed["groups"][0]["terms"]] == ["uno", "dos"]
    gone = client.delete(f"/synonyms/{g['id']}").json()
    assert gone["deleted_at"] and gone["deleted_by"] == "investigador"
    assert client.get("/synonyms").json()["count"] == 0
    with_deleted = client.get("/synonyms", params={"deleted": True}).json()
    assert [(x["label"], x["deleted_by"]) for x in with_deleted["groups"]] == [("Idea", "investigador")]
    assert [(x["term"], x["deleted_by"]) for x in with_deleted["groups"][0]["terms"]] == [
        ("uno", None), ("dos", None), ("tres", "investigador")]  # fmt: skip
    assert [a[0] for a in actions(db)] == ["synonym_added", "synonym_added", "synonym_edited", "synonym_deleted",
                                           "synonym_edited", "synonym_deleted"]  # fmt: skip
    r = client.delete(f"/synonyms/{g['id']}")
    assert r.status_code == 404 and "No existe el grupo" in r.json()["error"]


def test_a_failed_change_leaves_nothing_half_done(setup):
    client, db, _ = setup
    r = client.post("/synonyms", json={"label": "Idea", "terms": [{"term": "uno"}, {"term": "UNO"}]})
    assert r.status_code == 400
    assert client.get("/synonyms").json()["count"] == 0
    assert actions(db) == []


def test_a_deleted_group_comes_back_when_added_again(setup):
    client, db, _ = setup
    g = client.post("/synonyms", json={"label": "Idea", "terms": [{"term": "uno"}, {"term": "dos"}]}).json()
    client.delete(f"/synonyms/{g['id']}")
    back = client.post("/synonyms", json={"label": "idea"}).json()
    assert back["id"] == g["id"] and back["deleted_at"] is None
    assert [t["term"] for t in back["terms"]] == ["uno", "dos"]
    assert [a[0] for a in actions(db)][-1] == "synonym_restored"
    r = client.patch(f"/synonyms/terms/{g['terms'][0]['id']}", json={"term": "dos"})
    assert r.status_code == 400 and "ya está en este grupo" in r.json()["error"]


def test_a_restored_glossary_pair_is_logged_as_restored(setup):
    client, db, _ = setup
    added = client.post("/glossary", json={"term_es": "gestión", "term_en": "management"}).json()
    assert client.delete(f"/glossary/{added['id']}").json()["deleted_by"] == "investigador"
    back = client.post("/glossary", json={"term_es": "Gestión", "term_en": "management"}).json()
    assert back["id"] == added["id"] and back["deleted_at"] is None and back["deleted_by"] is None
    assert [a[0] for a in actions(db)] == ["glossary_added", "glossary_deleted", "glossary_restored"]
