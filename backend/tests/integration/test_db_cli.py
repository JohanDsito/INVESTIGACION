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


# --- cargar-json ---------------------------------------------------------------------------


def _write_json(tmp_path, data, name="doc.json"):
    import json

    path = tmp_path / name
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


@pytest.mark.postgres
def test_cargar_json_loads_and_summarizes(migrated_db, make_document, tmp_path):
    path = _write_json(tmp_path, make_document(doc_id=None))

    result = _run(["cargar-json", str(path), "--doc-id", "DOC-064"], tmp_path, migrated_db)

    assert result.returncode == 0, result.stderr
    assert "DOC-064" in result.stdout
    assert "Páginas: 3" in result.stdout
    assert "Fragmentos: 4" in result.stdout
    assert "3 alta" in result.stdout


@pytest.mark.postgres
def test_cargar_json_twice_explains_how_to_replace(migrated_db, make_document, tmp_path):
    path = _write_json(tmp_path, make_document())
    assert _run(["cargar-json", str(path)], tmp_path, migrated_db).returncode == 0

    again = _run(["cargar-json", str(path)], tmp_path, migrated_db)
    assert again.returncode == 1
    assert "DOC-900" in again.stderr and "--reemplazar" in again.stderr

    replaced = _run(["cargar-json", str(path), "--reemplazar"], tmp_path, migrated_db)
    assert replaced.returncode == 0, replaced.stderr
    assert "Reemplazado" in replaced.stdout


@pytest.mark.postgres
def test_cargar_json_without_doc_id_assigns_one_and_says_so(migrated_db, make_document, tmp_path):
    path = _write_json(tmp_path, make_document(doc_id=None))
    result = _run(["cargar-json", str(path)], tmp_path, migrated_db)
    assert result.returncode == 0, result.stderr
    assert "DOC-064" in result.stdout
    assert "asignado por el sistema" in result.stdout
    assert "--doc-id" in result.stdout  # recuerda cómo usar el DOC_ID de la matriz


@pytest.mark.postgres
def test_cargar_json_with_bad_doc_id_fails_in_spanish(migrated_db, make_document, tmp_path):
    path = _write_json(tmp_path, make_document(doc_id=None))
    result = _run(["cargar-json", str(path), "--doc-id", "DOC-7"], tmp_path, migrated_db)
    assert result.returncode == 1
    assert "DOC_ID mal formado" in result.stderr
    assert "Traceback" not in result.stderr


def test_cargar_json_with_missing_file_fails_before_connecting(tmp_path):
    result = _run(["cargar-json", str(tmp_path / "no_existe.json")], tmp_path, "postgresql://x@127.0.0.1:1/x")
    assert result.returncode == 1
    assert "No existe" in result.stderr


# --- uso y aviso del 80 % --------------------------------------------------------------------


def _set_limit(url, limit_bytes):
    import psycopg

    with psycopg.connect(url) as conn:
        conn.execute("UPDATE admin.storage_settings SET limit_bytes = %s", (limit_bytes,))


@pytest.mark.postgres
def test_uso_shows_usage_and_every_table(migrated_db, tmp_path):
    result = _run(["uso"], tmp_path, migrated_db)
    assert result.returncode == 0, result.stderr
    assert "de 500,0 MB" in result.stdout
    assert "aviso al 80 %" in result.stdout
    assert "chunks" in result.stdout and "pages" in result.stdout
    assert "Aviso:" not in result.stdout


@pytest.mark.postgres
def test_uso_warns_above_the_threshold(migrated_db, tmp_path):
    _set_limit(migrated_db, 1_000_000)  # la base vacía ya ocupa varios MB
    result = _run(["uso"], tmp_path, migrated_db)
    assert result.returncode == 0, result.stderr
    assert "Aviso:" in result.stdout


@pytest.mark.postgres
def test_cargar_json_warns_after_loading_when_space_is_short(migrated_db, make_document, tmp_path):
    path = _write_json(tmp_path, make_document())
    normal = _run(["cargar-json", str(path)], tmp_path, migrated_db)
    assert normal.returncode == 0, normal.stderr
    assert "Aviso:" not in normal.stdout
    assert "Espacio usado" in normal.stdout

    _set_limit(migrated_db, 1_000_000)
    again = _run(["cargar-json", str(path), "--reemplazar"], tmp_path, migrated_db)
    assert again.returncode == 0, again.stderr  # la carga se hace; solo se avisa
    assert "Reemplazado" in again.stdout
    assert "Aviso:" in again.stdout
