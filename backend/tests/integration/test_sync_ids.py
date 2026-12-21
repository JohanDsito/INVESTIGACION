"""sincronizar-ids: sube los contadores al número más alto de la matriz y nunca los baja."""

import os
import subprocess
import sys

import psycopg
import pytest

from api.db.ids import sync_counters

pytestmark = pytest.mark.postgres

def _counters(url):
    with psycopg.connect(url) as conn:
        return dict(conn.execute("SELECT kind, last_value FROM id_counters").fetchall())


def test_raises_counters_to_the_matrix(migrated_db):
    with psycopg.connect(migrated_db) as conn:
        changes = sync_counters(conn, doc_max=75, evid_max=12)
    assert changes == {"DOC": (63, 75), "EVID": (0, 12)}
    assert _counters(migrated_db) == {"DOC": 75, "EVID": 12}


def test_never_lowers_a_counter(migrated_db):
    with psycopg.connect(migrated_db) as conn:
        conn.execute("UPDATE id_counters SET last_value = 90 WHERE kind = 'DOC'")
    with psycopg.connect(migrated_db) as conn:
        changes = sync_counters(conn, doc_max=63, evid_max=0)
    assert changes == {"DOC": (90, 90), "EVID": (0, 0)}


def test_next_id_after_sync(migrated_db):
    with psycopg.connect(migrated_db) as conn:
        sync_counters(conn, doc_max=80, evid_max=5)
        assert conn.execute("SELECT next_id('DOC'), next_id('EVID')").fetchone() == ("DOC-081", "EVID-006")


def _run(args, cwd, url):
    env = {k: v for k, v in os.environ.items() if k != "DATABASE_URL"}
    env.update(PYTHONIOENCODING="utf-8", DATABASE_URL=url)
    return subprocess.run(
        [sys.executable, "-m", "api.db", *args],
        cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8", timeout=120,
    )


def test_cli_reports_before_and_after(migrated_db, tmp_path, make_matrix):
    path = make_matrix(tmp_path / "m.xlsx", docs=["DOC-001", "DOC-066"], evids=["EVID-004", "x"])

    result = _run(["sincronizar-ids", str(path)], tmp_path, migrated_db)

    assert result.returncode == 0, result.stderr
    assert "DOC: 63 → 66" in result.stdout
    assert "EVID: 0 → 4" in result.stdout
    assert "09 Registro Evidencias!A5" in result.stdout  # valor ignorado, informado
    assert _counters(migrated_db) == {"DOC": 66, "EVID": 4}


def test_cli_with_missing_matrix_fails_before_connecting(tmp_path):
    result = _run(["sincronizar-ids", str(tmp_path / "no.xlsx")], tmp_path, "postgresql://x@127.0.0.1:1/x")
    assert result.returncode == 1
    assert "No existe" in result.stderr
    assert "Traceback" not in result.stderr
