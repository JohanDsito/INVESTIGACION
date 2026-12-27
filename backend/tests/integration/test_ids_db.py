"""Migración 0003: contadores de DOC_ID y EVID_ID, next_id() y disparador de documents."""

import shutil
import threading
from pathlib import Path

import psycopg
import pytest

from api.db.load_json import load_document
from api.db.migrate import apply_migrations

pytestmark = pytest.mark.postgres

REPO_MIGRATIONS = Path(__file__).resolve().parents[3] / "db" / "migrations"


def _scalar(url, sql, params=()):
    with psycopg.connect(url) as conn:
        return conn.execute(sql, params).fetchone()[0]


def _counter(url, kind):
    return _scalar(url, "SELECT last_value FROM id_counters WHERE kind = %s", (kind,))


def test_counters_start_after_the_matrix(migrated_db):
    assert _counter(migrated_db, "DOC") == 63
    assert _counter(migrated_db, "EVID") == 0


def test_next_id_is_consecutive_and_padded(migrated_db):
    with psycopg.connect(migrated_db) as conn:
        ids = [conn.execute("SELECT next_id('DOC')").fetchone()[0] for _ in range(3)]
        evid = conn.execute("SELECT next_id('EVID')").fetchone()[0]
    assert ids == ["DOC-064", "DOC-065", "DOC-066"]
    assert evid == "EVID-001"


def test_a_rolled_back_transaction_leaves_no_gap(migrated_db):
    with psycopg.connect(migrated_db) as conn:
        with pytest.raises(RuntimeError):
            with conn.transaction():
                conn.execute("SELECT next_id('DOC')")
                raise RuntimeError("falla después de pedir el número")
        assert conn.execute("SELECT next_id('DOC')").fetchone()[0] == "DOC-064"


def test_numbers_from_1000_on_are_not_truncated(migrated_db):
    with psycopg.connect(migrated_db) as conn:
        conn.execute("UPDATE id_counters SET last_value = 998 WHERE kind = 'DOC'")
        ids = [conn.execute("SELECT next_id('DOC')").fetchone()[0] for _ in range(3)]
    assert ids == ["DOC-999", "DOC-1000", "DOC-1001"]


def test_concurrent_callers_never_get_the_same_number(migrated_db):
    results: list[str] = []
    lock = threading.Lock()
    errors: list[BaseException] = []

    def worker():
        try:
            with psycopg.connect(migrated_db, autocommit=True) as conn:
                for _ in range(20):
                    value = conn.execute("SELECT next_id('EVID')").fetchone()[0]
                    with lock:
                        results.append(value)
        except BaseException as exc:  # noqa: BLE001 - se informa abajo
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(5)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert errors == []
    assert sorted(results) == [f"EVID-{n:03d}" for n in range(1, 101)]


def test_unknown_kind_is_an_error(migrated_db):
    with psycopg.connect(migrated_db) as conn:
        with pytest.raises(psycopg.errors.RaiseException, match="AG"):
            conn.execute("SELECT next_id('AG')")


def test_counters_reject_invalid_values(migrated_db):
    with psycopg.connect(migrated_db) as conn:
        with pytest.raises(psycopg.errors.CheckViolation):
            conn.execute("UPDATE id_counters SET last_value = -1 WHERE kind = 'DOC'")
    with psycopg.connect(migrated_db) as conn:
        with pytest.raises(psycopg.errors.CheckViolation):
            conn.execute("INSERT INTO id_counters (kind, last_value) VALUES ('XYZ', 1)")


# --- Documentos -------------------------------------------------------------------------------


def test_document_without_doc_id_gets_the_next_one(migrated_db, make_document):
    with psycopg.connect(migrated_db) as conn:
        first = load_document(conn, make_document(sha256="a" * 64, doc_id=None))
    with psycopg.connect(migrated_db) as conn:
        second = load_document(conn, make_document(sha256="b" * 64, doc_id=None))
    assert (first.doc_id, second.doc_id) == ("DOC-064", "DOC-065")
    assert first.doc_id_assigned and second.doc_id_assigned


def test_matrix_doc_id_is_accepted_and_does_not_move_the_counter(migrated_db, make_document):
    with psycopg.connect(migrated_db) as conn:
        result = load_document(conn, make_document(doc_id=None), doc_id="DOC-012")
    assert result.doc_id == "DOC-012" and not result.doc_id_assigned
    assert _counter(migrated_db, "DOC") == 63


def test_manual_doc_id_above_the_counter_raises_it(migrated_db, make_document):
    with psycopg.connect(migrated_db) as conn:
        load_document(conn, make_document(sha256="a" * 64), doc_id="DOC-070")
    assert _counter(migrated_db, "DOC") == 70
    with psycopg.connect(migrated_db) as conn:
        assert load_document(conn, make_document(sha256="b" * 64, doc_id=None)).doc_id == "DOC-071"


def test_changing_a_doc_id_to_a_higher_one_raises_the_counter(migrated_db, make_document):
    with psycopg.connect(migrated_db) as conn:
        load_document(conn, make_document(), doc_id="DOC-010")
        conn.execute("UPDATE documents SET doc_id = 'DOC-1200'")
    assert _counter(migrated_db, "DOC") == 1200


def test_deleting_a_document_never_lowers_the_counter(migrated_db, make_document):
    with psycopg.connect(migrated_db) as conn:
        load_document(conn, make_document(doc_id=None))
        conn.execute("DELETE FROM documents")
    assert _counter(migrated_db, "DOC") == 64
    with psycopg.connect(migrated_db) as conn:
        assert load_document(conn, make_document(doc_id=None)).doc_id == "DOC-065"


def test_a_failed_load_does_not_consume_a_doc_id(migrated_db, make_document):
    bad = make_document(doc_id=None)
    bad["pages"][0]["printed"]["confidence"] = "alta"
    with psycopg.connect(migrated_db) as conn:
        with pytest.raises(Exception):
            load_document(conn, bad)
    assert _counter(migrated_db, "DOC") == 63


def test_replace_keeps_the_assigned_doc_id(migrated_db, make_document):
    with psycopg.connect(migrated_db) as conn:
        first = load_document(conn, make_document(doc_id=None))
    with psycopg.connect(migrated_db) as conn:
        again = load_document(conn, make_document(doc_id=None), replace=True)
    assert again.doc_id == first.doc_id == "DOC-064"
    assert not again.doc_id_assigned
    assert _counter(migrated_db, "DOC") == 64


def test_migration_starts_the_counter_above_documents_already_loaded(
    empty_db, migrations_dir, make_document
):
    """Si la base ya tiene documentos (p. ej. DOC-080), el contador arranca en su número."""
    for path in sorted(REPO_MIGRATIONS.glob("000[12]_*.sql")):
        shutil.copy(path, migrations_dir / path.name)
    with psycopg.connect(empty_db) as conn:
        apply_migrations(conn, migrations_dir)
        # Solo la fila del documento: el cargador de hoy escribe columnas de migraciones posteriores.
        conn.execute(
            "INSERT INTO documents (doc_id, source_file, sha256, page_count, schema_version, processor_version, "
            "processing_config, printed_page_summary) VALUES ('DOC-080', 'libro.pdf', repeat('a', 64), 1, "
            "'1.0', '0.1.0', '{}', '{}')"
        )
    with psycopg.connect(empty_db) as conn:
        apply_migrations(conn, REPO_MIGRATIONS)
    assert _counter(empty_db, "DOC") == 80
