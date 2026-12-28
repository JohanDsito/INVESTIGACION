"""Sinónimos históricos: grupos y términos, con registro de acciones (CLAUDE.md §19, tarea 4).

Los grupos y términos de estas pruebas son inventados: la lista real es material del cliente."""

import psycopg
import pytest

from api.auth import create_user
from api.evidences import Actor
from api.search.synonyms import find_synonyms
from api.synonyms import (
    SynonymError,
    SynonymNotFound,
    add_group,
    add_term,
    confirm_term,
    delete_group,
    delete_term,
    edit_group,
    edit_term,
    list_groups,
)

pytestmark = pytest.mark.postgres


@pytest.fixture
def db(migrated_db):
    with psycopg.connect(migrated_db) as conn:
        uid = create_user(conn, "investigador", "clave de prueba larga")
    return migrated_db, Actor(uid, "investigador")


def actions(conn):
    return conn.execute(
        "SELECT action, username, origin, detail FROM admin.audit_log WHERE action LIKE 'synonym%%' ORDER BY id"
    ).fetchall()


def test_a_group_is_created_with_its_terms(db):
    url, actor = db
    with psycopg.connect(url) as conn:
        g = add_group(conn, actor, " Idea  inventada ", "nota del grupo",
                      [{"term": "palabra uno"}, {"term": "palabra dos", "period": "años sesenta", "note": "n"}])  # fmt: skip
        assert (g.label, g.note) == ("Idea inventada", "nota del grupo")
        assert [(t.term, t.period, t.note, t.status) for t in g.terms] == [
            ("palabra uno", None, None, "confirmed"), ("palabra dos", "años sesenta", "n", "confirmed")]  # fmt: skip
        assert actions(conn) == [("synonym_added", "investigador", "api",
                                  {"group_id": g.id, "term_ids": [t.id for t in g.terms]})]  # fmt: skip
        assert [x.id for x in list_groups(conn)] == [g.id]
        # la búsqueda en la biblioteca ya los usa
        assert find_synonyms(conn, "palabra uno", ()).expansions


def test_group_and_term_rules(db):
    url, actor = db
    with psycopg.connect(url) as conn:
        g = add_group(conn, actor, "Idea", None, [{"term": "uno"}])
        with pytest.raises(SynonymError, match="Ya existe un grupo"):
            add_group(conn, actor, "IDEA", None, [])
        with pytest.raises(SynonymError, match="ya está en este grupo"):
            add_term(conn, actor, g.id, "Uno")
        with pytest.raises(SynonymError, match="ya está en este grupo"):
            add_group(conn, actor, "Otra", None, [{"term": "dos"}, {"term": "Dós"}])
        with pytest.raises(SynonymError, match="nombre del grupo está vacío"):
            add_group(conn, actor, "  ", None, [])
        with pytest.raises(SynonymError, match="término está vacío"):
            add_term(conn, actor, g.id, " ")
        with pytest.raises(SynonymError, match="200 caracteres"):
            add_term(conn, actor, g.id, "x" * 201)
        # un término puede estar en varios grupos
        other = add_group(conn, actor, "Otra idea", None, [{"term": "uno"}])
        assert other.terms[0].term == "uno"
        assert [a[0] for a in actions(conn)] == ["synonym_added", "synonym_added"]


def test_terms_can_be_added_edited_confirmed_and_deleted(db):
    url, actor = db
    with psycopg.connect(url) as conn:
        g = add_group(conn, actor, "Idea", None, [{"term": "uno"}])
        t = add_term(conn, actor, g.id, "dos", period="1970", note=None)
        assert t.status == "confirmed" and t.group_id == g.id
        edited = edit_term(conn, actor, t.id, {"period": "décadas de 1970 y 1980"})
        assert (edited.term, edited.period) == ("dos", "décadas de 1970 y 1980")
        with pytest.raises(SynonymError, match="No hay cambios"):
            edit_term(conn, actor, t.id, {"term": "dos"})
        with pytest.raises(SynonymError, match="no se puede cambiar"):
            edit_term(conn, actor, t.id, {"group_id": 5})
        with pytest.raises(SynonymError, match="ya está confirmado"):
            confirm_term(conn, actor, t.id)
        conn.execute("UPDATE synonym_terms SET status = 'proposed' WHERE id = %s", (t.id,))
        assert confirm_term(conn, actor, t.id).status == "confirmed"
        delete_term(conn, actor, t.id)
        assert [x.term for x in list_groups(conn)[0].terms] == ["uno"]
        assert actions(conn)[1:] == [
            ("synonym_added", "investigador", "api", {"group_id": g.id, "term_ids": [t.id]}),
            ("synonym_edited", "investigador", "api", {"group_id": g.id, "term_id": t.id, "fields": ["period"]}),
            ("synonym_confirmed", "investigador", "api", {"group_id": g.id, "term_id": t.id}),
            ("synonym_deleted", "investigador", "api", {"group_id": g.id, "term_id": t.id}),
        ]
        with pytest.raises(SynonymNotFound, match=f"No existe el término {t.id}"):
            delete_term(conn, actor, t.id)


def test_editing_a_proposed_term_confirms_it(db):
    url, actor = db
    with psycopg.connect(url) as conn:
        g = add_group(conn, actor, "Idea", None, [{"term": "uno"}])
        conn.execute("UPDATE synonym_terms SET status = 'proposed'")
        assert edit_term(conn, actor, g.terms[0].id, {"note": "mía"}).status == "confirmed"


def test_groups_can_be_renamed_and_deleted_with_their_terms(db):
    url, actor = db
    with psycopg.connect(url) as conn:
        g = add_group(conn, actor, "Idea", None, [{"term": "uno"}, {"term": "dos"}])
        add_group(conn, actor, "Otra", None, [])
        with pytest.raises(SynonymError, match="Ya existe un grupo"):
            edit_group(conn, actor, g.id, {"label": "otra"})
        renamed = edit_group(conn, actor, g.id, {"label": "Idea nueva", "note": "x"})
        assert (renamed.label, renamed.note) == ("Idea nueva", "x")
        delete_group(conn, actor, g.id)
        assert [x.label for x in list_groups(conn)] == ["Otra"]
        assert conn.execute("SELECT count(*) FROM synonym_terms").fetchone()[0] == 0
        assert actions(conn)[-2:] == [
            ("synonym_edited", "investigador", "api", {"group_id": g.id, "fields": ["label", "note"]}),
            ("synonym_deleted", "investigador", "api", {"group_id": g.id, "terms": 2}),
        ]
        with pytest.raises(SynonymNotFound, match=f"No existe el grupo {g.id}"):
            edit_group(conn, actor, g.id, {"label": "z"})
        with pytest.raises(SynonymNotFound):
            add_term(conn, actor, g.id, "tres")
