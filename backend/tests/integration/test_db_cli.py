"""Comando ``python -m api.db migrar``, ejecutado como lo haría el desarrollador."""

import os
import socket
import subprocess
import sys

import pytest

PASSWORD = "secreto-que-no-debe-salir"


def _run(args, cwd, database_url=None):
    env = {k: v for k, v in os.environ.items() if k != "DATABASE_URL"}
    env["PYTHONIOENCODING"] = "utf-8"
    if database_url is not None:
        env["DATABASE_URL"] = database_url
    return subprocess.run(
        [sys.executable, "-m", "api.db", *args],
        cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8", timeout=120,
    )


@pytest.mark.postgres
def test_migrar_applies_then_reports_nothing_pending(
    pg_cluster, empty_db, migrations_dir, write_sql, tmp_path
):
    write_sql(migrations_dir, "0001_create_a.sql", "CREATE TABLE a (id int);\n")
    # El clúster de prueba usa "trust": acepta la contraseña sin comprobarla.
    url = empty_db.replace("postgres@", f"postgres:{PASSWORD}@")

    first = _run(["migrar", "--migraciones", str(migrations_dir)], tmp_path, url)
    assert first.returncode == 0, first.stderr
    assert "0001_create_a" in first.stdout
    assert "Aplicada" in first.stdout

    second = _run(["migrar", "--migraciones", str(migrations_dir)], tmp_path, url)
    assert second.returncode == 0, second.stderr
    assert "No hay migraciones pendientes" in second.stdout

    for result in (first, second):
        assert PASSWORD not in result.stdout + result.stderr


@pytest.mark.postgres
def test_migrar_reads_database_url_from_env_file_in_current_folder(
    empty_db, migrations_dir, write_sql, tmp_path
):
    write_sql(migrations_dir, "0001_create_a.sql", "CREATE TABLE a (id int);\n")
    (tmp_path / ".env").write_text(f"DATABASE_URL={empty_db}\n", encoding="utf-8")

    result = _run(["migrar", "--migraciones", str(migrations_dir)], tmp_path)
    assert result.returncode == 0, result.stderr
    assert "0001_create_a" in result.stdout


@pytest.mark.postgres
def test_migrar_reports_a_modified_migration(empty_db, migrations_dir, write_sql, tmp_path):
    write_sql(migrations_dir, "0001_create_a.sql", "CREATE TABLE a (id int);\n")
    assert _run(["migrar", "--migraciones", str(migrations_dir)], tmp_path, empty_db).returncode == 0
    write_sql(migrations_dir, "0001_create_a.sql", "CREATE TABLE a (id bigint);\n")

    result = _run(["migrar", "--migraciones", str(migrations_dir)], tmp_path, empty_db)
    assert result.returncode == 1
    assert "0001_create_a" in result.stderr
    assert "modific" in result.stderr


def test_migrar_without_database_url_fails_in_spanish(migrations_dir, tmp_path):
    result = _run(["migrar", "--migraciones", str(migrations_dir)], tmp_path)
    assert result.returncode == 1
    assert "DATABASE_URL" in result.stderr


def test_migrar_with_unreachable_server_hides_the_password(migrations_dir, tmp_path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]  # puerto libre: nadie escucha en él
    url = f"postgresql://postgres:{PASSWORD}@127.0.0.1:{port}/postgres?connect_timeout=3"

    result = _run(["migrar", "--migraciones", str(migrations_dir)], tmp_path, url)
    assert result.returncode == 1
    assert "No se pudo conectar" in result.stderr
    assert PASSWORD not in result.stdout + result.stderr


def test_migrar_with_bad_folder_fails_cleanly(tmp_path):
    result = _run(
        ["migrar", "--migraciones", str(tmp_path / "no_existe")], tmp_path, "postgresql://x@127.0.0.1/x"
    )
    assert result.returncode == 1
    assert "no_existe" in result.stderr
    assert "Traceback" not in result.stderr
