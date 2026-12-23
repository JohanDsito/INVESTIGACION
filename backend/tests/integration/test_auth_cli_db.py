"""Comandos de cuentas de ``python -m api.db`` (Paso API, tarea 2)."""

import os
import re
import subprocess
import sys

import psycopg
import pytest

from api.auth import authenticate

PW = "clave de prueba larga"


def _run(args, cwd, database_url=None, stdin=None):
    env = {k: v for k, v in os.environ.items() if k != "DATABASE_URL"}
    env["PYTHONIOENCODING"] = "utf-8"
    if database_url is not None:
        env["DATABASE_URL"] = database_url
    return subprocess.run([sys.executable, "-m", "api.db", *args], cwd=cwd, env=env, input=stdin,
                          capture_output=True, text=True, encoding="utf-8", timeout=120)  # fmt: skip


@pytest.mark.postgres
def test_account_lifecycle(migrated_db, tmp_path):
    created = _run(["crear-usuario", "Investigador", "--nombre", "El investigador", "--contrasena-stdin"],
                   tmp_path, migrated_db, stdin=PW + "\n")  # fmt: skip
    assert created.returncode == 0, created.stderr
    assert "Cuenta creada: investigador" in created.stdout
    assert PW not in created.stdout + created.stderr

    again = _run(["crear-usuario", "investigador", "--contrasena-stdin"], tmp_path, migrated_db, stdin=PW + "\n")
    assert again.returncode == 1 and "Ya existe" in again.stderr

    users = _run(["usuarios"], tmp_path, migrated_db)
    assert "investigador (El investigador)" in users.stdout

    token_out = _run(["crear-token-procesador", "investigador", "--nombre", "PC del investigador"], tmp_path, migrated_db)
    assert token_out.returncode == 0, token_out.stderr
    token_id = int(re.search(r"n\.º (\d+)", token_out.stdout).group(1))
    lines = token_out.stdout.splitlines()
    token = next(lines[i + 1].strip() for i, line in enumerate(lines) if line.startswith("Token del procesador"))
    assert "no se vuelve a mostrar" in token_out.stdout
    with psycopg.connect(migrated_db) as conn:
        assert authenticate(conn, token).kind == "processor"

    listed = _run(["tokens"], tmp_path, migrated_db)
    assert f"n.º {token_id} · investigador · procesador «PC del investigador»" in listed.stdout
    assert token not in listed.stdout  # el token no se vuelve a mostrar

    revoked = _run(["revocar", str(token_id)], tmp_path, migrated_db)
    assert revoked.returncode == 0 and "Revocado" in revoked.stdout
    with psycopg.connect(migrated_db) as conn:
        assert authenticate(conn, token) is None

    changed = _run(["cambiar-contrasena", "investigador", "--contrasena-stdin"], tmp_path, migrated_db,
                   stdin="una contraseña nueva\n")  # fmt: skip
    assert changed.returncode == 0, changed.stderr

    log = _run(["registro"], tmp_path, migrated_db)
    assert log.returncode == 0
    for action in ("cuenta creada", "token creado", "token revocado", "contraseña cambiada"):
        assert action in log.stdout, action
    assert "desde un comando" in log.stdout


def test_short_password_fails_before_connecting(tmp_path):
    r = _run(["crear-usuario", "nuevo", "--contrasena-stdin"], tmp_path, "postgresql://x@127.0.0.1:1/x", stdin="corta\n")
    assert r.returncode == 1
    assert "al menos 12" in r.stderr
    assert "No se pudo conectar" not in r.stderr


@pytest.mark.postgres
def test_errors_are_in_spanish(migrated_db, tmp_path):
    bad_name = _run(["crear-usuario", "a b", "--contrasena-stdin"], tmp_path, migrated_db, stdin=PW + "\n")
    assert bad_name.returncode == 1 and "nombre de usuario" in bad_name.stderr
    unknown = _run(["crear-token-procesador", "nadie"], tmp_path, migrated_db)
    assert unknown.returncode == 1 and "No existe la cuenta" in unknown.stderr
    missing = _run(["revocar", "999"], tmp_path, migrated_db)
    assert missing.returncode == 1 and "999" in missing.stderr
    for r in (bad_name, unknown, missing):
        assert "Traceback" not in r.stderr
