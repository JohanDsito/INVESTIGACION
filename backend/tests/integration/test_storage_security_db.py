"""Migración 0006: uso de espacio con aviso del 80 % y seguridad (RLS, permisos de Supabase)."""

import uuid
from pathlib import Path

import psycopg
import pytest

from api.db.migrate import apply_migrations

pytestmark = pytest.mark.postgres

REPO_MIGRATIONS = Path(__file__).resolve().parents[3] / "db" / "migrations"


def _usage(url):
    with psycopg.connect(url) as conn:
        return conn.execute(
            "SELECT used_bytes, limit_bytes, warn_bytes, used_ratio, warning FROM admin.storage_usage()"
        ).fetchone()


# --- Espacio -----------------------------------------------------------------------------------


def test_default_limit_is_half_a_gigabyte_with_warning_at_80_percent(migrated_db):
    used, limit, warn, ratio, warning = _usage(migrated_db)
    assert (limit, warn) == (500_000_000, 400_000_000)
    assert 0 < used < warn
    assert ratio == pytest.approx(used / limit, rel=1e-6)
    assert warning is False


def test_warning_turns_on_above_the_threshold(migrated_db):
    used = _usage(migrated_db)[0]
    with psycopg.connect(migrated_db) as conn:
        conn.execute("UPDATE admin.storage_settings SET limit_bytes = %s", (int(used / 0.9),))
    assert _usage(migrated_db)[4] is True  # usa ~90 % del límite


def test_threshold_can_be_changed(migrated_db):
    used = _usage(migrated_db)[0]
    with psycopg.connect(migrated_db) as conn:
        conn.execute(
            "UPDATE admin.storage_settings SET limit_bytes = %s, warn_ratio = 0.95", (int(used / 0.9),)
        )
    assert _usage(migrated_db)[4] is False  # 90 % < 95 %


@pytest.mark.parametrize(
    ("column", "value"), [("limit_bytes", 0), ("warn_ratio", 0), ("warn_ratio", 1.5)]
)
def test_settings_reject_invalid_values(migrated_db, column, value):
    with psycopg.connect(migrated_db) as conn:
        with pytest.raises(psycopg.errors.CheckViolation):
            conn.execute(f"UPDATE admin.storage_settings SET {column} = %s", (value,))


def test_settings_have_exactly_one_row(migrated_db):
    with psycopg.connect(migrated_db) as conn:
        with pytest.raises(psycopg.errors.IntegrityError):
            conn.execute("INSERT INTO admin.storage_settings (limit_bytes, warn_ratio) VALUES (1, 0.5)")


def test_table_sizes_lists_every_table_with_its_indexes(migrated_db):
    with psycopg.connect(migrated_db) as conn:
        rows = conn.execute(
            "SELECT table_name, table_bytes, index_bytes, total_bytes FROM admin.table_sizes()"
        ).fetchall()
    names = {row[0] for row in rows}
    assert {"documents", "pages", "chunks", "evidences", "synonym_terms"} <= names
    assert all(row[3] == row[1] + row[2] for row in rows)


# --- Seguridad -------------------------------------------------------------------------------


def test_every_public_table_has_row_level_security(migrated_db):
    with psycopg.connect(migrated_db) as conn:
        without_rls = [
            row[0]
            for row in conn.execute(
                "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p') AND NOT c.relrowsecurity"
            )
        ]
    assert without_rls == []


def test_views_respect_the_permissions_of_the_caller(migrated_db):
    with psycopg.connect(migrated_db) as conn:
        definer_views = [
            row[0]
            for row in conn.execute(
                "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE n.nspname = 'public' AND c.relkind = 'v' "
                "AND NOT coalesce(c.reloptions @> ARRAY['security_invoker=true'], false)"
            )
        ]
    assert definer_views == []


@pytest.fixture
def supabase_like_db(pg_cluster):
    """Base con los roles y permisos por defecto que Supabase da a anon y authenticated."""
    name = f"t_sec_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(pg_cluster.url(), autocommit=True) as admin:
        admin.execute(
            "DO $$ BEGIN "
            "IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'anon') THEN CREATE ROLE anon NOLOGIN; END IF; "
            "IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'authenticated') "
            "THEN CREATE ROLE authenticated NOLOGIN; END IF; END $$"
        )
        admin.execute(f'CREATE DATABASE "{name}" TEMPLATE template0 ENCODING \'UTF8\'')
    url = pg_cluster.url(name)
    with psycopg.connect(url, autocommit=True) as conn:
        for kind in ("TABLES", "SEQUENCES", "FUNCTIONS"):
            conn.execute(
                f"ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON {kind} TO anon, authenticated"
            )
        conn.execute("GRANT USAGE ON SCHEMA public TO anon, authenticated")
    with psycopg.connect(url) as conn:
        apply_migrations(conn, REPO_MIGRATIONS)
    try:
        yield url
    finally:
        with psycopg.connect(pg_cluster.url(), autocommit=True) as admin:
            admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


@pytest.mark.parametrize("role", ["anon", "authenticated"])
def test_public_roles_have_no_privileges_on_tables(supabase_like_db, role):
    with psycopg.connect(supabase_like_db) as conn:
        granted = conn.execute(
            "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p', 'v', 'S') "
            "AND (has_table_privilege(%(r)s, c.oid, 'SELECT') OR has_table_privilege(%(r)s, c.oid, 'INSERT') "
            "     OR has_table_privilege(%(r)s, c.oid, 'UPDATE') OR has_table_privilege(%(r)s, c.oid, 'DELETE'))",
            {"r": role},
        ).fetchall()
    assert granted == []


@pytest.mark.parametrize("role", ["anon", "authenticated"])
def test_public_roles_cannot_execute_project_functions(supabase_like_db, role):
    with psycopg.connect(supabase_like_db) as conn:
        executable = [
            row[0]
            for row in conn.execute(
                "SELECT p.proname FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
                "WHERE n.nspname = 'public' AND has_function_privilege(%s, p.oid, 'EXECUTE')",
                (role,),
            )
        ]
    assert executable == []


def test_anon_is_denied_when_it_tries(supabase_like_db, make_document):
    from api.db.load_json import load_document

    with psycopg.connect(supabase_like_db) as conn:
        load_document(conn, make_document())
    with psycopg.connect(supabase_like_db) as conn:
        conn.execute("SET ROLE anon")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("SELECT * FROM documents")
    with psycopg.connect(supabase_like_db) as conn:
        conn.execute("SET ROLE anon")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("SELECT next_id('DOC')")


def test_rls_hides_rows_even_if_someone_grants_access_by_mistake(supabase_like_db, make_document):
    from api.db.load_json import load_document

    with psycopg.connect(supabase_like_db) as conn:
        load_document(conn, make_document())
        conn.execute("GRANT SELECT, UPDATE ON documents TO anon")  # error humano simulado
    with psycopg.connect(supabase_like_db) as conn:
        conn.execute("SET ROLE anon")
        assert conn.execute("SELECT count(*) FROM documents").fetchone()[0] == 0
        assert conn.execute("UPDATE documents SET title = 'x'").rowcount == 0


def test_the_owner_still_reads_and_writes(supabase_like_db, make_document):
    from api.db.load_json import load_document

    with psycopg.connect(supabase_like_db) as conn:
        result = load_document(conn, make_document(doc_id=None))
        assert result.doc_id == "DOC-064"
        assert conn.execute("SELECT count(*) FROM chunks").fetchone()[0] == 4


# --- Esquema admin: cuentas, sesiones y registro de acciones (0011) ---------------------------------


@pytest.mark.parametrize("role", ["anon", "authenticated"])
def test_public_roles_cannot_reach_the_admin_schema(supabase_like_db, role):
    with psycopg.connect(supabase_like_db) as conn:
        assert conn.execute("SELECT has_schema_privilege(%s, 'admin', 'USAGE')", (role,)).fetchone()[0] is False
        conn.execute(f"SET ROLE {role}")
        for table in ("admin.users", "admin.sessions", "admin.login_locks", "admin.audit_log", "admin.web_search_usage"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute(f"SELECT * FROM {table}")
            conn.rollback()
            conn.execute(f"SET ROLE {role}")


def test_admin_auth_tables_have_rls(supabase_like_db):
    with psycopg.connect(supabase_like_db) as conn:
        without = conn.execute(
            "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname = 'admin' AND c.relkind = 'r' AND NOT c.relrowsecurity "
            "AND c.relname IN ('users', 'sessions', 'login_locks', 'audit_log', 'web_search_usage')"
        ).fetchall()
    assert without == []
