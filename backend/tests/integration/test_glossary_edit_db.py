"""Glosario: añadir, editar, confirmar y borrar, con quién y registro de acciones (CLAUDE.md §19, tarea 4)."""

import psycopg
import pytest

from api.auth import create_user
from api.evidences import Actor
from api.glossary import (
    GlossaryError,
    GlossaryNotFound,
    SeedEntry,
    active_entries,
    add_entry,
    confirm_entry,
    delete_entry,
    edit_entry,
    list_entries,
    load_seed,
)

pytestmark = pytest.mark.postgres

PW = "clave de prueba larga"


@pytest.fixture
def db(migrated_db):
    with psycopg.connect(migrated_db) as conn:
        uid = create_user(conn, "investigador", PW)
        load_seed(conn, [SeedEntry("calidad", "quality", None), SeedEntry("docente", "teacher", "nota")])
    return migrated_db, Actor(uid, "investigador")


def actions(conn):
    return conn.execute(
        "SELECT action, username, origin, detail FROM admin.audit_log WHERE action LIKE 'glossary%%' ORDER BY id"
    ).fetchall()


def by_es(conn, term):
    return next(e for e in list_entries(conn) if e.term_es == term)


def test_list_gives_everything_the_screen_needs(db):
    url, _ = db
    with psycopg.connect(url) as conn:
        entries = list_entries(conn)
    assert [(e.term_es, e.term_en, e.note, e.status, e.origin) for e in entries] == [
        ("calidad", "quality", None, "proposed", "seed"), ("docente", "teacher", "nota", "proposed", "seed")]  # fmt: skip
    assert entries[0].confirmed_at is None and entries[0].confirmed_username is None
    assert entries[0].edited_at is None and entries[0].deleted_at is None


def test_confirm_records_who_and_when(db):
    url, actor = db
    with psycopg.connect(url) as conn:
        e = confirm_entry(conn, actor, by_es(conn, "calidad").id)
        assert (e.status, e.confirmed_username) == ("confirmed", "investigador")
        assert e.confirmed_at is not None
        assert actions(conn) == [("glossary_confirmed", "investigador", "api", {"id": e.id})]
        with pytest.raises(GlossaryError, match="ya está confirmada"):
            confirm_entry(conn, actor, e.id)


def test_add_by_the_researcher_is_confirmed_in_their_name(db):
    url, actor = db
    with psycopg.connect(url) as conn:
        e = add_entry(conn, actor, "  gestión   escolar ", "school management", "  mía ")
        assert (e.term_es, e.term_en, e.note, e.status, e.origin) == (
            "gestión escolar", "school management", "mía", "confirmed", "user")  # fmt: skip
        assert e.confirmed_username == "investigador"
        assert actions(conn) == [("glossary_added", "investigador", "api", {"id": e.id})]
        assert "gestión escolar" in {x.term_es for x in active_entries(conn)}


def test_the_same_pair_cannot_be_added_twice(db):
    url, actor = db
    with psycopg.connect(url) as conn:
        with pytest.raises(GlossaryError, match="ya está en el glosario"):
            add_entry(conn, actor, "Calidad", "QUALITY", None)
        # otra traducción del mismo término sí se puede
        assert add_entry(conn, actor, "calidad", "quality of education", None).term_en == "quality of education"


def test_adding_a_deleted_pair_brings_it_back(db):
    url, actor = db
    with psycopg.connect(url) as conn:
        old = by_es(conn, "docente")
        delete_entry(conn, actor, old.id)
        back = add_entry(conn, actor, "Docente", "teacher", "otra nota")
        assert back.id == old.id
        assert (back.term_es, back.deleted_at, back.status, back.note) == ("Docente", None, "confirmed", "otra nota")
        assert back.deleted_username is None
        # en el registro queda como «recuperado», no como «añadido» (decisión del 28 dic. 2026)
        assert [a[0] for a in actions(conn)] == ["glossary_deleted", "glossary_restored"]
        assert actions(conn)[1][3] == {"id": old.id}


@pytest.mark.parametrize(
    ("es", "en", "note", "message"),
    [
        ("", "quality", None, "en español está vacío"),
        ("calidad", "   ", None, "en inglés está vacío"),
        ("x" * 201, "quality", None, "200 caracteres"),
        ("calidad", "y" * 201, None, "200 caracteres"),
        ("calidad", "quality2", "n" * 2001, "2000 caracteres"),
    ],
)
def test_invalid_entries_are_rejected_in_spanish(db, es, en, note, message):
    url, actor = db
    with psycopg.connect(url) as conn:
        with pytest.raises(GlossaryError, match=message):
            add_entry(conn, actor, es, en, note)
        assert actions(conn) == []


def test_edit_changes_only_what_is_given_and_confirms(db):
    url, actor = db
    with psycopg.connect(url) as conn:
        e = by_es(conn, "docente")
        edited = edit_entry(conn, actor, e.id, {"term_en": "teacher (school)"})
        assert (edited.term_es, edited.term_en, edited.note) == ("docente", "teacher (school)", "nota")
        assert edited.status == "confirmed" and edited.confirmed_username == "investigador"
        assert edited.edited_at is not None
        assert actions(conn) == [("glossary_edited", "investigador", "api", {"id": e.id, "fields": ["term_en"]})]
        # la nota se puede vaciar
        assert edit_entry(conn, actor, e.id, {"note": "  "}).note is None


def test_edit_without_changes_is_rejected(db):
    url, actor = db
    with psycopg.connect(url) as conn:
        e = by_es(conn, "docente")
        with pytest.raises(GlossaryError, match="No hay cambios"):
            edit_entry(conn, actor, e.id, {"term_en": "teacher"})
        with pytest.raises(GlossaryError, match="no se puede cambiar"):
            edit_entry(conn, actor, e.id, {"status": "confirmed"})
        assert actions(conn) == []


def test_edit_into_an_existing_pair_is_rejected(db):
    url, actor = db
    with psycopg.connect(url) as conn:
        e = by_es(conn, "docente")
        with pytest.raises(GlossaryError, match="ya está en el glosario"):
            edit_entry(conn, actor, e.id, {"term_es": "calidad", "term_en": "Quality"})


def test_delete_hides_it_and_the_seed_does_not_bring_it_back(db):
    url, actor = db
    with psycopg.connect(url) as conn:
        e = by_es(conn, "calidad")
        delete_entry(conn, actor, e.id)
        assert "calidad" not in {x.term_es for x in active_entries(conn)}
        assert "calidad" not in {x.term_es for x in list_entries(conn)}
        gone = next(x for x in list_entries(conn, include_deleted=True) if x.term_es == "calidad")
        assert gone.deleted_at is not None and gone.deleted_username == "investigador"
        assert load_seed(conn, [SeedEntry("calidad", "quality", None)]).added == 0
        assert actions(conn) == [("glossary_deleted", "investigador", "api", {"id": e.id})]
        with pytest.raises(GlossaryNotFound):
            delete_entry(conn, actor, e.id)
        with pytest.raises(GlossaryNotFound):
            confirm_entry(conn, actor, e.id)
        with pytest.raises(GlossaryNotFound):
            edit_entry(conn, actor, e.id, {"note": "x"})


def test_unknown_entry_is_not_found(db):
    url, actor = db
    with psycopg.connect(url) as conn:
        with pytest.raises(GlossaryNotFound, match="No existe la entrada 9999 del glosario"):
            confirm_entry(conn, actor, 9999)


def test_an_action_from_a_command_says_so(db):
    url, actor = db
    with psycopg.connect(url) as conn:
        delete_entry(conn, actor, by_es(conn, "calidad").id, origin="command")
        assert actions(conn)[0][2] == "command"
