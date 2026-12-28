"""Migración 0013: la base protege la trazabilidad de las evidencias y guarda quién decidió."""

import psycopg
import pytest

from api.auth.accounts import create_user, record
from api.db.load_json import load_document

pytestmark = pytest.mark.postgres

OLD_ACTIONS = [
    "login", "login_failed", "login_blocked", "logout", "user_created", "password_changed",
    "token_created", "token_revoked", "document_uploaded", "document_replaced", "pdf_link",
]  # fmt: skip
NEW_ACTIONS = ["evidence_saved", "evidence_edited", "evidence_discarded", "evidence_restored"]


@pytest.fixture
def db(migrated_db, make_document):
    with psycopg.connect(migrated_db) as conn:
        load_document(conn, make_document())
        create_user(conn, "investigador", "contraseña-de-prueba-larga")
        doc = conn.execute("SELECT id FROM documents").fetchone()[0]
        conn.execute(
            "INSERT INTO evidences (document_id, quote, page_locator, pdf_page_start, pdf_page_end, "
            "printed_page_start, printed_page_end, printed_confidence_start, printed_confidence_end) "
            "VALUES (%s, 'la sociología reflexiva', 'p. 11', 1, 1, '11', '11', 'high', 'high')",
            (doc,),
        )
    return migrated_db


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("quote", "'otra cita'"),
        ("document_id", "document_id + 1"),
        ("page_locator", "'p. 12'"),
        ("pdf_page_start", "2"),
        ("pdf_page_end", "2"),
        ("printed_page_start", "'12'"),
        ("printed_page_end", "'12'"),
        ("printed_confidence_start", "'inferred'"),
        ("printed_confidence_end", "'none'"),
        ("printed_needs_review", "true"),
    ],
)
def test_traceability_cannot_be_changed_even_by_hand(db, column, value):
    with psycopg.connect(db) as conn:
        with pytest.raises(psycopg.errors.RaiseException, match="no se cambia"):
            conn.execute(f"UPDATE evidences SET {column} = {value}")


def test_other_fields_still_change_and_the_chunk_can_be_emptied(db):
    with psycopg.connect(db) as conn:
        conn.execute("UPDATE evidences SET notes = 'nota', claim = 'afirmación', exported_at = now(), chunk_id = NULL")
        assert conn.execute("SELECT notes, claim FROM evidences").fetchone() == ("nota", "afirmación")


def test_needs_review_defaults_to_false(db):
    with psycopg.connect(db) as conn:
        assert conn.execute("SELECT printed_needs_review FROM evidences").fetchone() == (False,)


def test_discard_and_restore_record_who(db):
    with psycopg.connect(db) as conn:
        (uid,) = conn.execute("SELECT id FROM admin.users").fetchone()
        conn.execute("SELECT discard_evidence('EVID-001', 'motivo', %s, 'investigador')", (uid,))
        conn.execute("SELECT restore_evidence('EVID-001', NULL, %s, 'investigador')", (uid,))
        rows = conn.execute("SELECT action, user_id, username FROM evidence_events ORDER BY id").fetchall()
    assert rows == [("discard", uid, "investigador"), ("restore", uid, "investigador")]


def test_old_calls_without_who_still_work_and_leave_who_empty(db):
    with psycopg.connect(db) as conn:
        conn.execute("SELECT discard_evidence('EVID-001', 'motivo')")
        conn.execute("SELECT restore_evidence('EVID-001')")
        rows = conn.execute("SELECT user_id, username FROM evidence_events").fetchall()
    assert rows == [(None, None), (None, None)]


def test_who_must_be_an_existing_account(db):
    with psycopg.connect(db) as conn:
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            conn.execute("SELECT discard_evidence('EVID-001', 'motivo', 999999, 'nadie')")


def test_audit_log_accepts_the_evidence_actions_and_keeps_the_old_ones(db):
    with psycopg.connect(db) as conn:
        for action in OLD_ACTIONS + NEW_ACTIONS:
            record(conn, action, "investigador")
        with pytest.raises(psycopg.errors.CheckViolation):
            record(conn, "evidence_deleted", "investigador")


def test_action_list_is_exactly_the_old_one_plus_the_evidence_actions(db):
    with psycopg.connect(db) as conn:
        (definition,) = conn.execute(
            "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = 'audit_log_action_check'"
        ).fetchone()
    found = [part.split("'")[1] for part in definition.split("ARRAY[")[1].split(",")]
    # Las migraciones posteriores (0018) solo agregan al final: la lista de 0013 queda igual y en su orden.
    assert found[: len(OLD_ACTIONS + NEW_ACTIONS)] == OLD_ACTIONS + NEW_ACTIONS
