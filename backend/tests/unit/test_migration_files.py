"""Descubrimiento y validación de los archivos de migración (sin base de datos)."""

from pathlib import Path

import pytest

from api.db.migrate import MigrationError, checksum, discover

REPO_MIGRATIONS = Path(__file__).resolve().parents[3] / "db" / "migrations"


def test_discovers_in_version_order_and_ignores_other_files(migrations_dir, write_sql):
    write_sql(migrations_dir, "0002_second.sql", "SELECT 2;")
    write_sql(migrations_dir, "0001_first.sql", "SELECT 1;")
    write_sql(migrations_dir, "0010_tenth.sql", "SELECT 10;")
    (migrations_dir / ".gitkeep").write_text("")
    (migrations_dir / "LEEME.md").write_text("notas")

    found = discover(migrations_dir)

    assert [m.version for m in found] == ["0001", "0002", "0010"]
    assert [m.name for m in found] == ["0001_first", "0002_second", "0010_tenth"]
    assert found[0].sql == "SELECT 1;"


@pytest.mark.parametrize(
    "filename", ["1_short.sql", "0001-dash.sql", "0001_Upper.sql", "0001_.sql", "abcd_x.sql"]
)
def test_rejects_badly_named_sql_files(migrations_dir, write_sql, filename):
    write_sql(migrations_dir, filename, "SELECT 1;")
    with pytest.raises(MigrationError, match=filename):
        discover(migrations_dir)


def test_rejects_duplicate_versions(migrations_dir, write_sql):
    write_sql(migrations_dir, "0001_a.sql", "SELECT 1;")
    write_sql(migrations_dir, "0001_b.sql", "SELECT 2;")
    with pytest.raises(MigrationError, match="0001"):
        discover(migrations_dir)


def test_missing_directory_is_an_error(tmp_path):
    with pytest.raises(MigrationError):
        discover(tmp_path / "no_existe")


def test_checksum_ignores_line_endings_but_not_content():
    assert checksum("SELECT 1;\nSELECT 2;\n") == checksum("SELECT 1;\r\nSELECT 2;\r\n")
    assert checksum("SELECT 1;") != checksum("SELECT 2;")


def test_byte_order_mark_is_ignored(migrations_dir):
    (migrations_dir / "0001_bom.sql").write_bytes("\ufeffSELECT 1;".encode("utf-8"))
    (found,) = discover(migrations_dir)
    assert found.sql == "SELECT 1;"
    assert found.checksum == checksum("SELECT 1;")


def test_repository_migrations_are_well_named():
    discover(REPO_MIGRATIONS)  # no debe lanzar
