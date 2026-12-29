"""Migración 0019: borrado con marca en los sinónimos y quién borró en el glosario (CLAUDE.md §19, tarea 4)."""

import shutil

import psycopg
import pytest

from api.auth.accounts import create_user, record
from api.db.migrate import apply_migrations

pytestmark = pytest.mark.postgres

BEFORE_0019 = [
    "login", "login_failed", "login_blocked", "logout", "user_created", "password_changed",
    "token_created", "token_revoked", "document_uploaded", "document_replaced", "pdf_link",
    "evidence_saved", "evidence_edited", "evidence_discarded", "evidence_restored",
    "glossary_added", "glossary_edited", "glossary_confirmed", "glossary_deleted",
    "synonym_added", "synonym_edited", "synonym_confirmed", "synonym_deleted",
]  # fmt: skip
NEW_0019 = ["glossary_restored", "synonym_restored"]


def _migrations(tmp_path, upto: str):
    from tests.conftest import MIGRATIONS_DIR  # noqa: PLC0415

    folder = tmp_path / "migraciones"
    folder.mkdir(exist_ok=True)
    for f in sorted(MIGRATIONS_DIR.glob("*.sql")):
        if f.name[:4] <= upto:
            shutil.copy(f, folder / f.name)
    return folder


def test_action_list_is_0018_plus_the_two_restored(migrated_db):
    with psycopg.connect(migrated_db) as conn:
        (definition,) = conn.execute(
            "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = 'audit_log_action_check'"
        ).fetchone()
        uid = create_user(conn, "investigador", "clave de prueba larga")
        for action in NEW_0019:
            record(conn, action, "investigador", user_id=uid)
        with pytest.raises(psycopg.errors.CheckViolation):
            record(conn, "synonym_recovered", "investigador", user_id=uid)
    found = [part.split("'")[1] for part in definition.split("ARRAY[")[1].split(",")]
    assert found[: len(BEFORE_0019 + NEW_0019)] == BEFORE_0019 + NEW_0019  # migraciones posteriores agregan al final


def test_who_deleted_only_with_a_deletion(migrated_db):
    with psycopg.connect(migrated_db) as conn:
        uid = create_user(conn, "investigador", "clave de prueba larga")
        gid = conn.execute("INSERT INTO synonym_groups (label) VALUES ('Idea') RETURNING id").fetchone()[0]
        tid = conn.execute("INSERT INTO synonym_terms (group_id, term) VALUES (%s, 'uno') RETURNING id", (gid,)).fetchone()[0]
        for table, row_id in (("synonym_groups", gid), ("synonym_terms", tid)):
            with pytest.raises(psycopg.errors.CheckViolation):
                with conn.transaction():
                    conn.execute(f"UPDATE {table} SET deleted_username = 'investigador' WHERE id = %s", (row_id,))
            conn.execute(
                f"UPDATE {table} SET deleted_at = now(), deleted_by = %s, deleted_username = 'investigador' WHERE id = %s",
                (uid, row_id),
            )
        rows = conn.execute(
            "SELECT deleted_at IS NOT NULL, deleted_username FROM synonym_groups UNION ALL "
            "SELECT deleted_at IS NOT NULL, deleted_username FROM synonym_terms"
        ).fetchall()
    assert rows == [(True, "investigador"), (True, "investigador")]


def test_glossary_entries_already_deleted_take_who_from_the_log(empty_db, tmp_path):
    with psycopg.connect(empty_db) as conn:
        apply_migrations(conn, _migrations(tmp_path, "0018"))
        uid = create_user(conn, "desarrollador", "clave de prueba larga")
        ids = [
            conn.execute(
                "INSERT INTO glossary_terms (term_es, term_en, seed_key) VALUES (%s, %s, %s) RETURNING id",
                (es, "x", f"{es}|x"),
            ).fetchone()[0]
            for es in ("borrada", "activa", "borrada sin registro")
        ]
        conn.execute("UPDATE glossary_terms SET deleted_at = now() WHERE id IN (%s, %s)", (ids[0], ids[2]))
        record(conn, "glossary_deleted", "otra", user_id=None, origin="command", detail={"id": ids[0]})
        record(conn, "glossary_deleted", "desarrollador", user_id=uid, origin="command", detail={"id": ids[0]})
        conn.commit()
        apply_migrations(conn, _migrations(tmp_path, "0019"))
        rows = conn.execute("SELECT term_es, deleted_by, deleted_username FROM glossary_terms ORDER BY id").fetchall()
    assert rows == [("borrada", uid, "desarrollador"), ("activa", None, None), ("borrada sin registro", None, None)]
