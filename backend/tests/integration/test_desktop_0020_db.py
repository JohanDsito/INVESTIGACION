"""Migración 0020: token del programa del PC del cliente y acción «document_edited» (CLAUDE.md §20)."""

import psycopg
import pytest

from api.auth.accounts import create_user, record

pytestmark = pytest.mark.postgres

BEFORE_0020 = [
    "login", "login_failed", "login_blocked", "logout", "user_created", "password_changed",
    "token_created", "token_revoked", "document_uploaded", "document_replaced", "pdf_link",
    "evidence_saved", "evidence_edited", "evidence_discarded", "evidence_restored",
    "glossary_added", "glossary_edited", "glossary_confirmed", "glossary_deleted",
    "synonym_added", "synonym_edited", "synonym_confirmed", "synonym_deleted",
    "glossary_restored", "synonym_restored",
]  # fmt: skip
NEW_0020 = ["document_edited"]


def test_action_list_is_0019_plus_document_edited(migrated_db):
    """Comparación que se muestra al desarrollador antes de aplicar 0020 en Supabase."""
    with psycopg.connect(migrated_db) as conn:
        (definition,) = conn.execute(
            "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = 'audit_log_action_check'"
        ).fetchone()
        uid = create_user(conn, "investigador", "clave de prueba larga")
        record(conn, "document_edited", "investigador", user_id=uid)
        with pytest.raises(psycopg.errors.CheckViolation):
            record(conn, "document_deleted", "investigador", user_id=uid)
    found = [part.split("'")[1] for part in definition.split("ARRAY[")[1].split(",")]
    assert found[: len(BEFORE_0020 + NEW_0020)] == BEFORE_0020 + NEW_0020


def _insert(conn, kind, expires):
    uid = conn.execute("SELECT id FROM admin.users").fetchone()[0]
    conn.execute(
        "INSERT INTO admin.sessions (user_id, token_hash, kind, expires_at) "
        "VALUES (%s, %s, %s, CASE WHEN %s THEN now() + interval '1 day' END)",
        (uid, bytes(32), kind, expires),
    )


@pytest.mark.parametrize("kind, expires, ok", [
    ("desktop", True, True), ("desktop", False, False),
    ("web", True, True), ("web", False, False),
    ("processor", False, True), ("processor", True, False),
    ("otro", True, False),
])  # fmt: skip
def test_only_the_processor_token_does_not_expire(migrated_db, kind, expires, ok):
    with psycopg.connect(migrated_db) as conn:
        create_user(conn, "investigador", "clave de prueba larga")
        if ok:
            _insert(conn, kind, expires)
        else:
            with pytest.raises(psycopg.errors.CheckViolation):
                _insert(conn, kind, expires)
