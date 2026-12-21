"""Aplicación de migraciones contra un clúster PostgreSQL desechable."""

from pathlib import Path

import psycopg
import pytest

from api.db.migrate import MigrationError, apply_migrations

pytestmark = pytest.mark.postgres

REPO_MIGRATIONS = Path(__file__).resolve().parents[3] / "db" / "migrations"

CREATE_A = "CREATE TABLE a (id int PRIMARY KEY);\n"
CREATE_B = "CREATE TABLE b (id int PRIMARY KEY);\nINSERT INTO b VALUES (1);\n"


def _applied(url: str) -> list[tuple[str, str]]:
    with psycopg.connect(url) as conn:
        return conn.execute(
            "SELECT version, name FROM admin.schema_migrations ORDER BY version"
        ).fetchall()


def _table_exists(url: str, table: str) -> bool:
    with psycopg.connect(url) as conn:
        return conn.execute("SELECT to_regclass(%s) IS NOT NULL", (table,)).fetchone()[0]


def _apply(url: str, directory: Path):
    with psycopg.connect(url) as conn:
        return apply_migrations(conn, directory)


def test_applies_from_scratch_and_records_each_file(empty_db, migrations_dir, write_sql):
    write_sql(migrations_dir, "0001_create_a.sql", CREATE_A)
    write_sql(migrations_dir, "0002_create_b.sql", CREATE_B)

    applied = _apply(empty_db, migrations_dir)

    assert [m.name for m in applied] == ["0001_create_a", "0002_create_b"]
    assert _applied(empty_db) == [("0001", "0001_create_a"), ("0002", "0002_create_b")]
    assert _table_exists(empty_db, "a") and _table_exists(empty_db, "b")


def test_running_again_changes_nothing(empty_db, migrations_dir, write_sql):
    write_sql(migrations_dir, "0001_create_a.sql", CREATE_A)
    _apply(empty_db, migrations_dir)

    assert _apply(empty_db, migrations_dir) == []
    assert _applied(empty_db) == [("0001", "0001_create_a")]


def test_only_pending_migrations_are_applied(empty_db, migrations_dir, write_sql):
    write_sql(migrations_dir, "0001_create_a.sql", CREATE_A)
    _apply(empty_db, migrations_dir)
    write_sql(migrations_dir, "0002_create_b.sql", CREATE_B)

    assert [m.version for m in _apply(empty_db, migrations_dir)] == ["0002"]


def test_modified_applied_migration_is_detected_and_blocks_everything(
    empty_db, migrations_dir, write_sql
):
    write_sql(migrations_dir, "0001_create_a.sql", CREATE_A)
    _apply(empty_db, migrations_dir)
    write_sql(migrations_dir, "0001_create_a.sql", CREATE_A + "-- cambio\n")
    write_sql(migrations_dir, "0002_create_b.sql", CREATE_B)

    with pytest.raises(MigrationError, match="0001_create_a.*modific"):
        _apply(empty_db, migrations_dir)
    assert not _table_exists(empty_db, "b")


def test_changing_only_line_endings_is_not_a_modification(empty_db, migrations_dir, write_sql):
    write_sql(migrations_dir, "0001_create_a.sql", CREATE_A)
    _apply(empty_db, migrations_dir)
    (migrations_dir / "0001_create_a.sql").write_bytes(CREATE_A.replace("\n", "\r\n").encode())

    assert _apply(empty_db, migrations_dir) == []


def test_missing_applied_migration_is_detected(empty_db, migrations_dir, write_sql):
    path = write_sql(migrations_dir, "0001_create_a.sql", CREATE_A)
    _apply(empty_db, migrations_dir)
    path.unlink()

    with pytest.raises(MigrationError, match="0001_create_a"):
        _apply(empty_db, migrations_dir)


def test_renamed_applied_migration_is_detected(empty_db, migrations_dir, write_sql):
    path = write_sql(migrations_dir, "0001_create_a.sql", CREATE_A)
    _apply(empty_db, migrations_dir)
    path.rename(migrations_dir / "0001_otro_nombre.sql")

    with pytest.raises(MigrationError, match="0001"):
        _apply(empty_db, migrations_dir)


def test_failed_migration_is_rolled_back_and_not_recorded(empty_db, migrations_dir, write_sql):
    write_sql(migrations_dir, "0001_create_a.sql", CREATE_A)
    write_sql(
        migrations_dir,
        "0002_broken.sql",
        "CREATE TABLE half_done (id int);\nSELECT * FROM tabla_que_no_existe;\n",
    )

    with pytest.raises(MigrationError, match="0002_broken"):
        _apply(empty_db, migrations_dir)

    assert _applied(empty_db) == [("0001", "0001_create_a")]
    assert not _table_exists(empty_db, "half_done")


def test_new_migration_older_than_the_last_applied_is_refused(empty_db, migrations_dir, write_sql):
    write_sql(migrations_dir, "0001_create_a.sql", CREATE_A)
    write_sql(migrations_dir, "0003_create_b.sql", CREATE_B)
    _apply(empty_db, migrations_dir)
    write_sql(migrations_dir, "0002_late.sql", "CREATE TABLE late (id int);\n")

    with pytest.raises(MigrationError, match="0002_late"):
        _apply(empty_db, migrations_dir)
    assert not _table_exists(empty_db, "late")


def test_sql_with_percent_signs_and_dollar_quoting_runs_verbatim(
    empty_db, migrations_dir, write_sql
):
    write_sql(
        migrations_dir,
        "0001_function.sql",
        "CREATE FUNCTION pct() RETURNS text LANGUAGE sql AS $$ SELECT '50%s %(x)s' $$;\n",
    )
    _apply(empty_db, migrations_dir)
    with psycopg.connect(empty_db) as conn:
        assert conn.execute("SELECT pct()").fetchone()[0] == "50%s %(x)s"


def test_control_table_lives_outside_the_public_schema(empty_db, migrations_dir, write_sql):
    write_sql(migrations_dir, "0001_create_a.sql", CREATE_A)
    _apply(empty_db, migrations_dir)
    assert not _table_exists(empty_db, "public.schema_migrations")
    assert _table_exists(empty_db, "admin.schema_migrations")


def test_repository_migrations_apply_from_scratch_and_are_idempotent(empty_db):
    first = _apply(empty_db, REPO_MIGRATIONS)
    assert len(_applied(empty_db)) == len(first)
    assert _apply(empty_db, REPO_MIGRATIONS) == []
