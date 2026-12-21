"""Migración 0001: extensiones, ``spanish_unaccent``, ``f_unaccent``, ``es_tsvector`` y ``es_tsquery``.

Las coincidencias palabra por palabra se prueban con la tabla de pares (test_search_pairs.py).
"""

import re
import uuid
from pathlib import Path

import psycopg
import pytest

from api.db.migrate import MigrationError, apply_migrations

pytestmark = pytest.mark.postgres

REPO_MIGRATIONS = Path(__file__).resolve().parents[3] / "db" / "migrations"


@pytest.fixture
def db(empty_db):
    with psycopg.connect(empty_db) as conn:
        apply_migrations(conn, REPO_MIGRATIONS)
    with psycopg.connect(empty_db) as conn:
        yield conn


def _volatility(conn, signature: str) -> str:
    return conn.execute(
        "SELECT provolatile FROM pg_proc WHERE oid = %s::regprocedure", (signature,)
    ).fetchone()[0]


def test_extensions_live_in_the_extensions_schema(db):
    rows = dict(
        db.execute(
            "SELECT e.extname, n.nspname FROM pg_extension e "
            "JOIN pg_namespace n ON n.oid = e.extnamespace "
            "WHERE e.extname IN ('unaccent', 'pg_trgm')"
        ).fetchall()
    )
    assert rows == {"unaccent": "extensions", "pg_trgm": "extensions"}


def test_f_unaccent_removes_accents_and_is_immutable(db):
    assert db.execute("SELECT f_unaccent('Educación Pública, sociología, ÁÉÍÓÚ')").fetchone()[0] == (
        "Educacion Publica, sociologia, AEIOU"
    )
    assert _volatility(db, "public.f_unaccent(text)") == "i"
    assert db.execute("SELECT f_unaccent(NULL)").fetchone()[0] is None


def test_functions_work_whatever_the_search_path(db):
    db.execute("SET search_path = pg_catalog")
    assert db.execute("SELECT public.f_unaccent('acción')").fetchone()[0] == "accion"
    assert db.execute(
        "SELECT public.es_tsvector('la evaluación') @@ public.es_tsquery('evaluaciones')"
    ).fetchone()[0]


def test_es_tsvector_ignores_default_text_search_config(db):
    text = "La evaluación de la calidad de la educación"
    db.execute("SET default_text_search_config = 'pg_catalog.english'")
    english = db.execute("SELECT es_tsvector(%s)::text", (text,)).fetchone()[0]
    db.execute("SET default_text_search_config = 'pg_catalog.simple'")
    simple = db.execute("SELECT es_tsvector(%s)::text", (text,)).fetchone()[0]
    assert english == simple


def test_es_tsvector_keeps_both_forms_and_is_immutable(db):
    cur = db.execute("SELECT lexeme FROM unnest(es_tsvector('la evaluación de la educación'))")
    lexemes = {row[0] for row in cur}
    assert {"evaluacion", "evalu", "educacion", "educ"} <= lexemes
    assert _volatility(db, "public.es_tsvector(text)") == "i"


def _alternatives(conn, text: str) -> list[set[str]]:
    """Raíces alternativas de cada palabra de la consulta (grupos unidos por AND)."""
    query = conn.execute("SELECT es_tsquery(%s)::text", (text,)).fetchone()[0]
    return [set(re.findall(r"'([^']*)'", group)) for group in query.split(" & ")]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("la evaluación de la educacion", [{"evaluacion", "evalu"}, {"educacion", "educ"}]),
        ("escolar", [{"escol", "escolar"}]),  # singular → también el plural
        ("regímenes", [{"regimen", "regim"}]),  # plural → también el singular
        ("luces", [{"luc", "luz"}]),  # -ces → -z
        ("vez", [{"vez", "vec"}]),  # -z → -ces
        ("clases", [{"clas"}]),  # vocal + es: sin variante extra
    ],
)
def test_es_tsquery_builds_alternatives_per_word(db, text, expected):
    assert _alternatives(db, text) == expected


def test_es_tsquery_with_only_stop_words_or_signs_is_empty(db):
    for text in ("de la", "¿?, ...", ""):
        assert db.execute("SELECT numnode(es_tsquery(%s))", (text,)).fetchone()[0] == 0
    assert db.execute("SELECT es_tsquery(NULL)").fetchone()[0] is None


def test_spanish_stop_words_are_not_indexed(db):
    cur = db.execute("SELECT DISTINCT lexeme FROM unnest(es_tsvector('de la calidad y el campo'))")
    assert sorted(row[0] for row in cur) == ["calid", "camp"]


def test_both_index_expressions_are_used(db):
    db.execute("CREATE TEMP TABLE sample (id int, body text)")
    db.execute(
        "INSERT INTO sample SELECT g, 'fragmento número ' || g || ' sobre la sociología reflexiva' "
        "FROM generate_series(1, 2000) g"
    )
    db.execute("CREATE INDEX sample_fts ON sample USING gin (public.es_tsvector(body))")
    db.execute(
        "CREATE INDEX sample_trgm ON sample "
        "USING gin (public.f_unaccent(lower(body)) extensions.gin_trgm_ops)"
    )
    db.execute("ANALYZE sample")
    db.execute("SET enable_seqscan = off")

    def plan(sql: str) -> str:
        return "\n".join(row[0] for row in db.execute("EXPLAIN " + sql))

    assert "sample_fts" in plan(
        "SELECT id FROM sample WHERE public.es_tsvector(body) @@ public.es_tsquery('sociologias')"
    )
    assert "sample_trgm" in plan(
        "SELECT id FROM sample "
        "WHERE public.f_unaccent(lower(body)) OPERATOR(extensions.%) 'sociologia reflexiba'"
    )


def test_trigrams_tolerate_ocr_errors(db):
    """Una cita bien escrita se parece a su versión con errores de OCR y no a otro texto."""
    quote = "la sociología reflexiva"
    ocr_text = "como decía, la soclologia refiexiva no es un método"
    unrelated = "el capital cultural se transmite en la familia"
    score = (
        "SELECT extensions.word_similarity("
        "public.f_unaccent(lower(%s)), public.f_unaccent(lower(%s)))"
    )
    assert db.execute(score, (quote, ocr_text)).fetchone()[0] > 0.5
    assert db.execute(score, (quote, unrelated)).fetchone()[0] < 0.4


def test_trigrams_cover_the_known_stemming_gap(db):
    """«escolar»/«escolares» no comparten raíz; por trigramas sí se parecen."""
    score = "SELECT extensions.word_similarity(%s, %s)"
    assert db.execute(score, ("escolar", "los rendimientos escolares")).fetchone()[0] >= 0.7


def test_migration_works_when_extensions_already_exist(empty_db):
    """En Supabase el esquema extensions y algunas extensiones pueden existir de antes."""
    with psycopg.connect(empty_db, autocommit=True) as conn:
        conn.execute("CREATE SCHEMA extensions")
        conn.execute("CREATE EXTENSION unaccent WITH SCHEMA extensions")
    with psycopg.connect(empty_db) as conn:
        applied = apply_migrations(conn, REPO_MIGRATIONS)
    assert applied and applied[0].name == "0001_extensions"


def test_migration_refuses_a_database_with_c_ctype(pg_cluster):
    """Con LC_CTYPE "C" la búsqueda en español indexaría mal: la migración se detiene."""
    name = f"t_c_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(pg_cluster.url(), autocommit=True) as admin:
        admin.execute(
            f"CREATE DATABASE \"{name}\" TEMPLATE template0 ENCODING 'UTF8' "
            "LC_COLLATE 'C' LC_CTYPE 'C'"
        )
    try:
        with psycopg.connect(pg_cluster.url(name)) as conn:
            with pytest.raises(MigrationError, match="LC_CTYPE"):
                apply_migrations(conn, REPO_MIGRATIONS)
        with psycopg.connect(pg_cluster.url(name)) as conn:
            nothing_left = conn.execute(
                "SELECT to_regprocedure('public.es_tsvector(text)') IS NULL"
            ).fetchone()[0]
        assert nothing_left
    finally:
        with psycopg.connect(pg_cluster.url(), autocommit=True) as admin:
            admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


def test_test_cluster_uses_a_utf8_ctype(db):
    """El clúster de prueba se parece a Supabase: signos y mayúsculas con tilde bien tratados."""
    vector = db.execute("SELECT es_tsvector('«la educación» — dijo… ¡sí!')::text").fetchone()[0]
    assert vector == "'dij':3,7 'educ':6 'educacion':2 'si':4"
