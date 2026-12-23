"""Esqueleto de la API (tarea 1 del Paso API, CLAUDE.md §15): ``/health``, pool y errores."""

import logging
import socket

import pytest
from fastapi.testclient import TestClient

from api.db.config import connection_params
from api.web.app import create_app
from api.web.settings import Settings

PASSWORD = "clave-que-no-debe-salir"


def _client(url: str, **kw) -> TestClient:
    settings = Settings(database=connection_params(url), **kw)
    return TestClient(create_app(settings), raise_server_exceptions=False)


@pytest.fixture
def unreachable_url():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]  # puerto libre: nadie escucha en él
    return f"postgresql://postgres:{PASSWORD}@127.0.0.1:{port}/postgres?connect_timeout=1"


# --- Con la base de pruebas ---------------------------------------------------------------------


@pytest.mark.postgres
def test_health_queries_the_database(migrated_db):
    with _client(migrated_db) as client:
        r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"estado": "ok", "base_de_datos": "ok"}
    assert r.headers["cache-control"] == "no-store"


@pytest.mark.postgres
def test_connections_get_a_statement_timeout(migrated_db):
    app = create_app(Settings(database=connection_params(migrated_db), statement_timeout_ms=12_345))
    with TestClient(app):
        with app.state.database.pool.connection() as conn:
            assert conn.execute("SHOW statement_timeout").fetchone()[0] == "12345ms"


@pytest.mark.postgres
def test_a_failed_request_rolls_back_and_frees_the_connection(migrated_db):
    app = create_app(Settings(database=connection_params(migrated_db), pool_max=1, pool_timeout=2))
    from fastapi import Depends

    from api.web.database import get_conn

    @app.get("/prueba-fallo")
    def boom(conn=Depends(get_conn)):
        conn.execute("CREATE TABLE prueba_rollback (id int)")
        raise RuntimeError("fallo a propósito")

    with TestClient(app, raise_server_exceptions=False) as client:
        assert client.get("/prueba-fallo").status_code == 500
        assert client.get("/health").status_code == 200  # la única conexión volvió al pool
        with app.state.database.pool.connection() as conn:
            assert conn.execute("SELECT to_regclass('prueba_rollback')").fetchone()[0] is None


# --- Sin base de datos ---------------------------------------------------------------------------


def test_health_is_503_when_the_database_is_down(unreachable_url, caplog):
    caplog.set_level(logging.DEBUG)
    with _client(unreachable_url, pool_timeout=1.5) as client:
        r = client.get("/health")
    assert r.status_code == 503
    assert "base de datos no está disponible" in r.json()["error"]
    assert PASSWORD not in r.text
    assert PASSWORD not in caplog.text


def test_errors_are_in_spanish(unreachable_url):
    with _client(unreachable_url, pool_timeout=0.5) as client:
        not_found = client.get("/no-existe")
        wrong_method = client.post("/health")
    assert not_found.status_code == 404
    assert not_found.json() == {"error": "No existe esa dirección."}
    assert wrong_method.status_code == 405
    assert wrong_method.json() == {"error": "Esa dirección no acepta este método."}


def test_validation_errors_name_the_field_without_echoing_the_input(unreachable_url):
    app = create_app(Settings(database=connection_params(unreachable_url), pool_timeout=0.5))

    @app.get("/prueba-limite")
    def limit(limite: int):
        return {"limite": limite}

    with TestClient(app) as client:
        r = client.get("/prueba-limite", params={"limite": "texto-enviado"})
        missing = client.get("/prueba-limite")
    assert r.status_code == 422
    assert r.json() == {
        "error": "Los datos enviados no son válidos.",
        "campos": [{"campo": "query.limite", "problema": "debe ser un número entero"}],
    }
    assert "texto-enviado" not in r.text
    assert missing.json()["campos"] == [{"campo": "query.limite", "problema": "falta"}]


def test_unexpected_errors_are_generic_and_the_log_has_no_message(unreachable_url, caplog):
    app = create_app(Settings(database=connection_params(unreachable_url), pool_timeout=0.5))

    secret = "texto del documento que no debe quedar en el registro"

    @app.get("/prueba-500")
    def boom():
        raise ValueError(secret)  # el texto llega en una variable, como el de un documento

    caplog.set_level(logging.ERROR, logger="api.web")
    with TestClient(app, raise_server_exceptions=False) as client:
        r = client.get("/prueba-500")
    assert r.status_code == 500
    assert r.json() == {"error": "Error interno del servidor."}
    assert "ValueError" in caplog.text and "/prueba-500" in caplog.text
    assert "texto del documento" not in caplog.text + r.text


def test_interactive_docs_are_off_by_default(unreachable_url):
    with _client(unreachable_url, pool_timeout=0.5) as client:
        for path in ("/docs", "/redoc", "/openapi.json"):
            assert client.get(path).status_code == 404, path
    with _client(unreachable_url, pool_timeout=0.5, docs=True) as client:
        assert client.get("/openapi.json").status_code == 200


def test_main_without_configuration_exits_with_a_spanish_message(tmp_path):
    import os
    import subprocess
    import sys

    env = {k: v for k, v in os.environ.items() if k != "DATABASE_URL"}
    env["PYTHONIOENCODING"] = "utf-8"
    r = subprocess.run([sys.executable, "-c", "import api.web.main"], cwd=tmp_path, env=env,
                       capture_output=True, text=True, encoding="utf-8", timeout=60)  # fmt: skip
    assert r.returncode != 0
    assert "Error de configuración: Falta DATABASE_URL" in r.stderr
    assert "Traceback" not in r.stderr
