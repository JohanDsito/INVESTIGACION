"""Migración 0005: grupos de sinónimos históricos definidos por el investigador."""

import psycopg
import pytest

pytestmark = pytest.mark.postgres


def _group(conn, label, note=None) -> int:
    return conn.execute(
        "INSERT INTO synonym_groups (label, note) VALUES (%s, %s) RETURNING id", (label, note)
    ).fetchone()[0]


def _term(conn, group_id, term, period=None):
    conn.execute(
        "INSERT INTO synonym_terms (group_id, term, period) VALUES (%s, %s, %s)",
        (group_id, term, period),
    )


def test_group_with_terms_and_periods(migrated_db):
    with psycopg.connect(migrated_db) as conn:
        group = _group(conn, "calidad", "Cómo se nombró la calidad en cada época")
        _term(conn, group, "calidad de la educación")
        _term(conn, group, "eficiencia interna", "décadas de 1960 y 1970")
        _term(conn, group, "rendimiento escolar")
        rows = conn.execute(
            "SELECT term, period FROM synonym_terms WHERE group_id = %s ORDER BY id", (group,)
        ).fetchall()
    assert rows == [
        ("calidad de la educación", None),
        ("eficiencia interna", "décadas de 1960 y 1970"),
        ("rendimiento escolar", None),
    ]


@pytest.mark.parametrize(
    "variant", ["eficiencia interna", "Eficiencia Interna", "EFICIENCIA INTERNA", "eficiéncia interna",
                "  eficiencia   interna  "]
)  # fmt: skip
def test_a_term_is_not_repeated_in_its_group_ignoring_accents_case_and_spaces(migrated_db, variant):
    with psycopg.connect(migrated_db) as conn:
        group = _group(conn, "calidad")
        _term(conn, group, "eficiencia interna")
    with psycopg.connect(migrated_db) as conn:
        with pytest.raises(psycopg.errors.UniqueViolation):
            _term(conn, group, variant)


def test_the_same_term_may_belong_to_two_groups(migrated_db):
    with psycopg.connect(migrated_db) as conn:
        first, second = _group(conn, "calidad"), _group(conn, "evaluación")
        _term(conn, first, "rendimiento escolar")
        _term(conn, second, "rendimiento escolar")


@pytest.mark.parametrize("variant", ["Calidad", "CALIDAD", " calidad ", "cálidad"])
def test_group_labels_are_unique_ignoring_accents_case_and_spaces(migrated_db, variant):
    with psycopg.connect(migrated_db) as conn:
        _group(conn, "calidad")
    with psycopg.connect(migrated_db) as conn:
        with pytest.raises(psycopg.errors.UniqueViolation):
            _group(conn, variant)


@pytest.mark.parametrize("blank", ["", "   ", "\t\n"])
def test_blank_labels_and_terms_are_rejected(migrated_db, blank):
    with psycopg.connect(migrated_db) as conn:
        with pytest.raises(psycopg.errors.CheckViolation):
            _group(conn, blank)
    with psycopg.connect(migrated_db) as conn:
        group = _group(conn, "calidad")
        with pytest.raises(psycopg.errors.CheckViolation):
            _term(conn, group, blank)


def test_a_term_needs_an_existing_group(migrated_db):
    with psycopg.connect(migrated_db) as conn:
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            _term(conn, 999, "huérfano")


def test_deleting_a_group_deletes_its_terms(migrated_db):
    with psycopg.connect(migrated_db) as conn:
        group = _group(conn, "calidad")
        _term(conn, group, "eficiencia interna")
        conn.execute("DELETE FROM synonym_groups")
        assert conn.execute("SELECT count(*) FROM synonym_terms").fetchone()[0] == 0


def test_f_norm_term_is_immutable_and_normalizes(migrated_db):
    with psycopg.connect(migrated_db) as conn:
        value = conn.execute("SELECT f_norm_term('  Eficiéncia   INTERNA\t')").fetchone()[0]
        volatility = conn.execute(
            "SELECT provolatile FROM pg_proc WHERE oid = 'public.f_norm_term(text)'::regprocedure"
        ).fetchone()[0]
    assert value == "eficiencia interna"
    assert volatility == "i"


def test_lookup_by_normalized_term_uses_an_index(migrated_db):
    with psycopg.connect(migrated_db) as conn:
        group = _group(conn, "calidad")
        for n in range(300):
            _term(conn, group, f"término {n}")
        conn.execute("ANALYZE synonym_terms")
        conn.execute("SET enable_seqscan = off")
        plan = "\n".join(
            r[0]
            for r in conn.execute(
                "EXPLAIN SELECT group_id FROM synonym_terms WHERE f_norm_term(term) = f_norm_term('Término 7')"
            )
        )
    assert "synonym_terms_norm_idx" in plan


def test_updated_at_changes_on_update(migrated_db):
    with psycopg.connect(migrated_db) as conn:
        _group(conn, "calidad")
    with psycopg.connect(migrated_db) as conn:
        before = conn.execute("SELECT updated_at FROM synonym_groups").fetchone()[0]
    with psycopg.connect(migrated_db) as conn:
        conn.execute("UPDATE synonym_groups SET note = 'otra nota'")
        after = conn.execute("SELECT updated_at FROM synonym_groups").fetchone()[0]
    assert after > before
