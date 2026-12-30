"""Migración 0022: exportar a la matriz (CLAUDE.md §23, tarea 1)."""

import shutil

import psycopg
import pytest

from api.auth.accounts import create_user, record
from api.db.load_json import load_document
from api.db.migrate import apply_migrations

pytestmark = pytest.mark.postgres

BEFORE_0022 = [
    "login", "login_failed", "login_blocked", "logout", "user_created", "password_changed",
    "token_created", "token_revoked", "document_uploaded", "document_replaced", "pdf_link",
    "evidence_saved", "evidence_edited", "evidence_discarded", "evidence_restored",
    "glossary_added", "glossary_edited", "glossary_confirmed", "glossary_deleted",
    "synonym_added", "synonym_edited", "synonym_confirmed", "synonym_deleted",
    "glossary_restored", "synonym_restored", "document_edited",
]  # fmt: skip
NEW_0022 = ["matrix_exported", "matrix_pasted", "matrix_discards_acknowledged"]


def _migrations(tmp_path, upto: str):
    from tests.conftest import MIGRATIONS_DIR  # noqa: PLC0415

    folder = tmp_path / "migraciones"
    folder.mkdir(exist_ok=True)
    for f in sorted(MIGRATIONS_DIR.glob("*.sql")):
        if f.name[:4] <= upto:
            shutil.copy(f, folder / f.name)
    return folder


def test_action_list_is_0021_plus_the_three_of_the_export(migrated_db):
    """Comparación que se muestra al desarrollador antes de aplicar 0022 en Supabase."""
    with psycopg.connect(migrated_db) as conn:
        (definition,) = conn.execute(
            "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = 'audit_log_action_check'"
        ).fetchone()
        uid = create_user(conn, "investigador", "clave de prueba larga")
        for action in NEW_0022:
            record(conn, action, "investigador", user_id=uid)
        with pytest.raises(psycopg.errors.CheckViolation):
            record(conn, "matrix_imported", "investigador", user_id=uid)
    found = [part.split("'")[1] for part in definition.split("ARRAY[")[1].split(",")]
    assert found[: len(BEFORE_0022 + NEW_0022)] == BEFORE_0022 + NEW_0022


def test_the_database_records_whether_the_doc_id_was_assigned(migrated_db, make_document):
    with psycopg.connect(migrated_db) as conn:
        typed = load_document(conn, make_document(sha256="a" * 64, doc_id="DOC-016"))
        assigned = load_document(conn, make_document(sha256="b" * 64, doc_id=None))
        rows = dict(conn.execute("SELECT doc_id, doc_id_assigned FROM documents").fetchall())
        # Cambiar el DOC_ID después (a mano) no toca la marca.
        conn.execute("UPDATE documents SET doc_id = 'DOC-070' WHERE doc_id = %s", (assigned.doc_id,))
        after = conn.execute("SELECT doc_id_assigned FROM documents WHERE doc_id = 'DOC-070'").fetchone()[0]
    assert typed.doc_id_assigned is False and assigned.doc_id_assigned is True
    assert rows == {"DOC-016": False, assigned.doc_id: True}
    assert after is True


def test_existing_documents_are_filled_by_the_matrix_rule(empty_db, tmp_path, make_document):
    with psycopg.connect(empty_db) as conn:
        apply_migrations(conn, _migrations(tmp_path, "0021"))
        load_document(conn, make_document(sha256="a" * 64, doc_id="DOC-016"))
        load_document(conn, make_document(sha256="b" * 64, doc_id="DOC-063"))
        load_document(conn, make_document(sha256="c" * 64, doc_id=None))  # DOC-064
        load_document(conn, make_document(sha256="d" * 64, doc_id="DOC-1000"))
        conn.commit()
        apply_migrations(conn, _migrations(tmp_path, "0022"))
        rows = dict(conn.execute("SELECT doc_id, doc_id_assigned FROM documents").fetchall())
        form = conn.execute("SELECT count(*) FROM documents WHERE form_exported_at IS NOT NULL").fetchone()[0]
    assert rows == {"DOC-016": False, "DOC-063": False, "DOC-064": True, "DOC-1000": True}
    assert form == 0


def _evidence(conn, document_id):
    return conn.execute(
        "INSERT INTO evidences (document_id, quote, verification_status) VALUES (%s, 'cita', 'Pendiente') "
        "RETURNING evid_id",
        (document_id,),
    ).fetchone()[0]


def test_export_warnings_respect_the_acknowledgement(migrated_db, make_document):
    with psycopg.connect(migrated_db) as conn:
        loaded = load_document(conn, make_document())
        evid = _evidence(conn, loaded.document_id)
        conn.execute("UPDATE evidences SET exported_at = now() WHERE evid_id = %s", (evid,))
        conn.execute("SELECT discard_evidence(%s, 'motivo')", (evid,))

        def warnings():
            return [r[0] for r in conn.execute("SELECT evid_id FROM evidences_export_warnings")]

        before = warnings()
        conn.execute("UPDATE evidences SET discard_ack_at = clock_timestamp() WHERE evid_id = %s", (evid,))
        acknowledged = warnings()
        # Restaurada y descartada de nuevo: el aviso vuelve.
        conn.execute("SELECT restore_evidence(%s)", (evid,))
        conn.commit()
        conn.execute("SELECT discard_evidence(%s, 'otro motivo')", (evid,))
        again = warnings()
    assert before == [evid] and acknowledged == [] and again == [evid]


def test_new_columns_are_not_reachable_by_the_api_roles(migrated_db):
    with psycopg.connect(migrated_db) as conn:
        rows = conn.execute(
            "SELECT table_name, column_name FROM information_schema.column_privileges "
            "WHERE grantee IN ('anon', 'authenticated') "
            "AND column_name IN ('doc_id_assigned', 'form_exported_at', 'discard_ack_at')"
        ).fetchall()
    assert rows == []
