"""Migración 0018: glosario español–inglés y estado de los sinónimos (CLAUDE.md §19, tarea 1)."""

import psycopg
import pytest

from api.auth.accounts import create_user, record

pytestmark = pytest.mark.postgres

BEFORE_0018 = [
    "login", "login_failed", "login_blocked", "logout", "user_created", "password_changed",
    "token_created", "token_revoked", "document_uploaded", "document_replaced", "pdf_link",
    "evidence_saved", "evidence_edited", "evidence_discarded", "evidence_restored",
]  # fmt: skip
NEW_0018 = [
    "glossary_added", "glossary_edited", "glossary_confirmed", "glossary_deleted",
    "synonym_added", "synonym_edited", "synonym_confirmed", "synonym_deleted",
]  # fmt: skip


def add(conn, es, en, **over):
    cols = {"term_es": es, "term_en": en, "seed_key": f"{es}|{en}".lower(), **over}
    names = ", ".join(cols)
    marks = ", ".join(["%s"] * len(cols))
    return conn.execute(f"INSERT INTO glossary_terms ({names}) VALUES ({marks}) RETURNING id", list(cols.values())).fetchone()[0]


# --- Glosario ------------------------------------------------------------------------------------


def test_a_new_entry_is_proposed_from_the_seed_by_default(migrated_db):
    with psycopg.connect(migrated_db) as conn:
        add(conn, "evaluación docente", "teacher evaluation")
        row = conn.execute(
            "SELECT status, origin, confirmed_at, confirmed_by, edited_at, deleted_at FROM glossary_terms"
        ).fetchone()
    assert row == ("proposed", "seed", None, None, None, None)


def test_the_same_pair_cannot_be_added_twice_ignoring_accents_and_case(migrated_db):
    with psycopg.connect(migrated_db) as conn:
        add(conn, "evaluación docente", "teacher evaluation")
        with pytest.raises(psycopg.errors.UniqueViolation):
            add(conn, "Evaluacion  Docente", "Teacher Evaluation")


def test_one_spanish_term_can_have_several_english_terms(migrated_db):
    with psycopg.connect(migrated_db) as conn:
        add(conn, "calidad de la educación", "education quality")
        add(conn, "calidad de la educación", "educational quality")
        (n,) = conn.execute("SELECT count(*) FROM glossary_terms").fetchone()
    assert n == 2


@pytest.mark.parametrize(
    "over",
    [
        {"term_es": "  "},
        {"term_en": ""},
        {"term_es": "x" * 201},
        {"status": "aprobado"},
        {"origin": "otro"},
        {"origin": "user"},  # una persona no tiene par del archivo
        {"seed_key": None},  # una entrada del archivo sí
        {"status": "confirmed"},  # confirmada sin fecha
        {"confirmed_at": "2026-12-27"},  # fecha sin estar confirmada
    ],
)
def test_the_database_rejects_invalid_entries(migrated_db, over):
    values = {"term_es": "deserción escolar", "term_en": "school dropout", **over}
    es, en = values.pop("term_es"), values.pop("term_en")
    with psycopg.connect(migrated_db) as conn:
        with pytest.raises(psycopg.errors.CheckViolation):
            add(conn, es, en, **values)


def test_a_confirmed_entry_keeps_who_and_when(migrated_db):
    with psycopg.connect(migrated_db) as conn:
        user = create_user(conn, "investigador", "clave de prueba larga")
        add(conn, "deserción escolar", "school dropout", status="confirmed", confirmed_at="2026-12-27T10:00:00Z",
            confirmed_by=user, confirmed_username="investigador")  # fmt: skip
        row = conn.execute("SELECT status, confirmed_username FROM glossary_terms").fetchone()
    assert row == ("confirmed", "investigador")


def test_updated_at_moves_on_change(migrated_db):
    with psycopg.connect(migrated_db) as conn:
        add(conn, "deserción escolar", "school dropout")
        (before,) = conn.execute("SELECT updated_at FROM glossary_terms").fetchone()
        conn.commit()
        conn.execute("UPDATE glossary_terms SET note = 'nota'")
        (after,) = conn.execute("SELECT updated_at FROM glossary_terms").fetchone()
    assert after > before


# --- Sinónimos -----------------------------------------------------------------------------------


def test_synonym_terms_get_a_status_confirmed_by_default(migrated_db):
    with psycopg.connect(migrated_db) as conn:
        (group,) = conn.execute("INSERT INTO synonym_groups (label) VALUES ('calidad') RETURNING id").fetchone()
        conn.execute("INSERT INTO synonym_terms (group_id, term) VALUES (%s, 'eficiencia interna')", (group,))
        conn.execute("INSERT INTO synonym_terms (group_id, term, status) VALUES (%s, 'rendimiento', 'proposed')", (group,))
        rows = conn.execute("SELECT term, status FROM synonym_terms ORDER BY id").fetchall()
        with pytest.raises(psycopg.errors.CheckViolation):
            conn.execute("INSERT INTO synonym_terms (group_id, term, status) VALUES (%s, 'otro', 'x')", (group,))
    assert rows == [("eficiencia interna", "confirmed"), ("rendimiento", "proposed")]


# --- Registro de acciones ------------------------------------------------------------------------


def test_audit_log_accepts_the_vocabulary_actions_and_keeps_the_old_ones(migrated_db):
    with psycopg.connect(migrated_db) as conn:
        for action in BEFORE_0018 + NEW_0018:
            record(conn, action, "investigador")
        with pytest.raises(psycopg.errors.CheckViolation):
            record(conn, "glossary_exported", "investigador")


def test_action_list_is_exactly_the_old_one_plus_the_vocabulary_actions(migrated_db):
    """Comparación que se muestra al desarrollador antes de aplicar 0018 en Supabase."""
    with psycopg.connect(migrated_db) as conn:
        (definition,) = conn.execute(
            "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = 'audit_log_action_check'"
        ).fetchone()
    found = [part.split("'")[1] for part in definition.split("ARRAY[")[1].split(",")]
    assert found[: len(BEFORE_0018 + NEW_0018)] == BEFORE_0018 + NEW_0018  # migraciones posteriores agregan al final
