"""cargar-codigos: códigos teóricos (hoja 02) y riesgos (hoja 12) desde la matriz, sin versionarlos."""

import hashlib
import os
import subprocess
import sys
from pathlib import Path

import psycopg
import pytest

from api.db.codes import load_codes, read_codes, read_validation_lists
from api.db.load_json import load_document

pytestmark = pytest.mark.postgres

REAL_MATRIX = (
    Path(__file__).resolve().parents[3] / "fixtures" / "Matriz Maestra Codificacion Bourdieu Integrada V7.xlsx"
)


def _codes(url):
    with psycopg.connect(url) as conn:
        return conn.execute("SELECT code, position, minimum_evidence FROM theory_codes ORDER BY position").fetchall()


def _risks(url):
    with psycopg.connect(url) as conn:
        return [r[0] for r in conn.execute("SELECT value FROM epistemic_risks ORDER BY position")]


def test_loads_codes_and_risks(migrated_db, tmp_path, make_matrix, code_row):
    path = make_matrix(tmp_path / "m.xlsx", codes=[code_row("TST"), code_row("PRB")], risks=("Ninguno", "R1"))
    with psycopg.connect(migrated_db) as conn:
        report = load_codes(conn, read_codes(path))
    assert (report.codes_added, report.codes_updated, report.risks_added) == (2, 0, 2)
    assert _codes(migrated_db) == [("TST", 1, "Evidencia mínima de TST"), ("PRB", 2, "Evidencia mínima de PRB")]
    assert _risks(migrated_db) == ["Ninguno", "R1"]


def test_loading_again_updates_texts_and_reports_what_left_the_matrix(
    migrated_db, tmp_path, make_matrix, code_row, make_document
):
    first = make_matrix(tmp_path / "a.xlsx", codes=[code_row("TST"), code_row("PRB")], risks=("Ninguno", "R1"))
    with psycopg.connect(migrated_db) as conn:
        load_codes(conn, read_codes(first))
        load_document(conn, make_document())
        doc = conn.execute("SELECT id FROM documents").fetchone()[0]
        conn.execute(
            "INSERT INTO evidences (document_id, quote, theory_code, epistemic_risk) "
            "VALUES (%s, 'cita', 'PRB', 'R1')",
            (doc,),
        )
    changed = list(code_row("TST"))
    changed[3] = "Evidencia mínima nueva"
    second = make_matrix(tmp_path / "b.xlsx", codes=[tuple(changed), code_row("NVO")], risks=("Ninguno",))
    with psycopg.connect(migrated_db) as conn:
        report = load_codes(conn, read_codes(second))

    assert (report.codes_added, report.codes_updated, report.codes_unchanged) == (1, 1, 0)
    assert report.codes_not_in_matrix == ["PRB"]  # se conserva: una evidencia lo usa
    assert report.risks_not_in_matrix == ["R1"]
    assert ("TST", 1, "Evidencia mínima nueva") in _codes(migrated_db)
    assert {c[0] for c in _codes(migrated_db)} == {"TST", "NVO", "PRB"}


def test_unchanged_reload_reports_no_changes(migrated_db, tmp_path, make_matrix, code_row):
    path = make_matrix(tmp_path / "m.xlsx", codes=[code_row("TST")], risks=("Ninguno",))
    with psycopg.connect(migrated_db) as conn:
        load_codes(conn, read_codes(path))
        report = load_codes(conn, read_codes(path))
    assert (report.codes_added, report.codes_updated, report.codes_unchanged) == (0, 0, 1)
    assert (report.risks_added, report.risks_unchanged) == (0, 1)


def _run(args, cwd, url):
    env = {k: v for k, v in os.environ.items() if k != "DATABASE_URL"}
    env.update(PYTHONIOENCODING="utf-8", DATABASE_URL=url)
    return subprocess.run(
        [sys.executable, "-m", "api.db", *args],
        cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8", timeout=120,
    )


def test_cli_loads_and_summarizes(migrated_db, tmp_path, make_matrix, code_row):
    path = make_matrix(tmp_path / "m.xlsx", codes=[code_row("TST"), code_row("PRB")], risks=("Ninguno",))
    result = _run(["cargar-codigos", str(path)], tmp_path, migrated_db)
    assert result.returncode == 0, result.stderr
    assert "Códigos teóricos: 2 (2 nuevos" in result.stdout
    assert "Riesgos epistemológicos: 1 (1 nuevos" in result.stdout


def test_cli_with_broken_matrix_fails_before_connecting(tmp_path):
    bad = tmp_path / "m.xlsx"
    bad.write_bytes(b"no es excel")
    result = _run(["cargar-codigos", str(bad)], tmp_path, "postgresql://x@127.0.0.1:1/x")
    assert result.returncode == 1
    assert "Traceback" not in result.stderr


# --- Matriz real (fixtures/) ------------------------------------------------------------------

SHEET_12_CHECKS = {
    "EstatutoEvidencia": "evidence_status",
    "FuentePrimaria": "primary_source_consulted",
    "EstatusVerificacion": "verification_status",
    "FuerzaSustentacion": "support_strength",
    "Hipotesis": "hypothesis",
}


@pytest.mark.fixtures_required
def test_real_matrix_loads_and_its_lists_match_the_database(migrated_db, make_document):
    """Las listas fijas de la migración son exactamente las de la hoja 12 del cliente."""
    if not REAL_MATRIX.is_file():
        pytest.skip("Falta la matriz en fixtures/ (material del cliente).")
    before = hashlib.sha256(REAL_MATRIX.read_bytes()).hexdigest()
    lists = read_validation_lists(REAL_MATRIX, list(SHEET_12_CHECKS))
    with psycopg.connect(migrated_db) as conn:
        report = load_codes(conn, read_codes(REAL_MATRIX))
        load_document(conn, make_document())
        doc = conn.execute("SELECT id FROM documents").fetchone()[0]
        hypotheses = {r[0] for r in conn.execute("SELECT code FROM hypotheses")}
    assert (report.codes_added, report.risks_added) == (31, 16)
    assert set(lists["Hipotesis"]) == hypotheses

    for header, column in SHEET_12_CHECKS.items():
        for value in lists[header]:  # cada valor de la matriz se acepta
            with psycopg.connect(migrated_db) as conn:
                conn.execute(
                    f"INSERT INTO evidences (document_id, quote, {column}) VALUES (%s, 'c', %s)",
                    (doc, value),
                )
    assert hashlib.sha256(REAL_MATRIX.read_bytes()).hexdigest() == before
