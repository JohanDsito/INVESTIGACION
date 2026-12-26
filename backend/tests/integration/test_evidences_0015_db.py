"""Migración 0015: traza del verificador en la evidencia (pasaje real encontrado y su parecido)."""

import psycopg
import pytest

from api.db.load_json import load_document

pytestmark = pytest.mark.postgres


@pytest.fixture
def db(migrated_db, make_document):
    with psycopg.connect(migrated_db) as conn:
        load_document(conn, make_document())
        doc = conn.execute("SELECT id FROM documents").fetchone()[0]
        conn.execute(
            "INSERT INTO evidences (document_id, quote, verifier_passage, verifier_similarity) "
            "VALUES (%s, 'la cita escrita', 'la cita encontrada', 93.0)",
            (doc,),
        )
    return migrated_db


def test_the_trace_is_saved_and_empty_by_default(db):
    with psycopg.connect(db) as conn:
        doc = conn.execute("SELECT id FROM documents").fetchone()[0]
        conn.execute("INSERT INTO evidences (document_id, quote) VALUES (%s, 'otra')", (doc,))
        rows = conn.execute(
            "SELECT verifier_passage, verifier_similarity FROM evidences ORDER BY evid_id"
        ).fetchall()
    assert [(p, float(s) if s is not None else None) for p, s in rows] == [("la cita encontrada", 93.0), (None, None)]


@pytest.mark.parametrize(
    ("passage", "similarity"),
    [("pasaje", None), (None, 90), ("pasaje", 100.1), ("pasaje", -1), ("  ", 90)],
)
def test_the_database_rejects_an_incomplete_or_invalid_trace(db, passage, similarity):
    with psycopg.connect(db) as conn:
        doc = conn.execute("SELECT id FROM documents").fetchone()[0]
        with pytest.raises(psycopg.errors.CheckViolation):
            conn.execute(
                "INSERT INTO evidences (document_id, quote, verifier_passage, verifier_similarity) "
                "VALUES (%s, 'c', %s, %s)",
                (doc, passage, similarity),
            )


@pytest.mark.parametrize(
    ("column", "value"),
    [("verifier_passage", "'otro pasaje'"), ("verifier_similarity", "99"), ("verifier_passage", "NULL")],
)
def test_the_trace_cannot_be_changed_even_by_hand(db, column, value):
    with psycopg.connect(db) as conn:
        with pytest.raises(psycopg.errors.RaiseException, match="no se cambian"):
            conn.execute(f"UPDATE evidences SET {column} = {value}")


def test_the_old_traceability_rules_still_hold(db):
    with psycopg.connect(db) as conn:
        with pytest.raises(psycopg.errors.RaiseException, match="no se cambian"), conn.transaction():
            conn.execute("UPDATE evidences SET quote = 'otra'")
        conn.execute("UPDATE evidences SET notes = 'nota'")  # lo demás sí cambia
        assert conn.execute("SELECT notes FROM evidences").fetchone() == ("nota",)


def test_the_active_view_has_the_new_columns(db):
    with psycopg.connect(db) as conn:
        row = conn.execute(
            "SELECT verifier_passage, verifier_similarity, printed_needs_review FROM evidences_active"
        ).fetchone()
    assert row[0] == "la cita encontrada" and row[2] is False
