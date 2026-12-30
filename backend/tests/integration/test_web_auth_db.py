"""Rutas de inicio de sesión de la API y protección de todas las rutas (Paso API, tarea 2)."""

import logging
import re
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient

from api.auth import create_processor_token, create_user
from api.db.config import connection_params
from api.web.app import create_app
from api.web.settings import Settings

pytestmark = pytest.mark.postgres

PW = "clave de prueba larga"
# "/" es la página de la interfaz (sin texto de documentos), si está compilada.
# "/guia-programa" es la guía pública del programa del PC (sin datos).
OPEN_ROUTES = {("GET", "/health"), ("POST", "/auth/login"), ("POST", "/auth/desktop/login"), ("GET", "/"),
               ("GET", "/guia-programa")}


@pytest.fixture
def setup(migrated_db):
    with psycopg.connect(migrated_db) as conn:
        create_user(conn, "investigador", PW, "Investigador")
        _, proc = create_processor_token(conn, "investigador", "PC")
    app = create_app(Settings(database=connection_params(migrated_db)))
    with TestClient(app) as client:
        yield client, app, migrated_db, proc


def _login(client, username="investigador", password=PW):
    return client.post("/auth/login", json={"username": username, "password": password})


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_login_me_logout(setup):
    client, _, _, _ = setup
    r = _login(client)
    assert r.status_code == 200
    body = r.json()
    assert body["token_type"] == "Bearer"
    assert body["idle_timeout_minutes"] == 720
    assert body["user"] == {"username": "investigador", "display_name": "Investigador"}
    token = body["token"]

    me = client.get("/auth/me", headers=_auth(token))
    assert me.status_code == 200
    assert me.json()["session"]["kind"] == "web"

    assert client.post("/auth/logout", headers=_auth(token)).status_code == 204
    after = client.get("/auth/me", headers=_auth(token))
    assert after.status_code == 401
    assert after.json() == {"error": "La sesión venció o no es válida. Inicia sesión de nuevo."}


def test_wrong_password_is_401_and_is_recorded(setup):
    client, _, url, _ = setup
    r = _login(client, password="contraseña equivocada")
    assert r.status_code == 401
    assert r.json() == {"error": "Usuario o contraseña incorrectos."}
    assert _login(client, username="nadie").json() == r.json()  # no dice si la cuenta existe
    with psycopg.connect(url) as conn:
        assert conn.execute("SELECT count(*) FROM admin.audit_log WHERE action = 'login_failed'").fetchone()[0] == 2


def test_sixth_attempt_is_429_with_retry_after(setup):
    client, _, url, _ = setup
    for _ in range(5):
        assert _login(client, password="contraseña equivocada").status_code == 401
    r = _login(client)  # incluso con la contraseña correcta
    assert r.status_code == 429
    assert "Espera 15 minutos" in r.json()["error"]
    assert 850 < int(r.headers["retry-after"]) <= 900
    with psycopg.connect(url) as conn:
        assert conn.execute("SELECT count(*) FROM admin.audit_log WHERE action = 'login_blocked'").fetchone()[0] == 1


def test_missing_or_malformed_authorization_is_401(setup):
    client, _, _, _ = setup
    for headers in ({}, {"Authorization": "token-suelto"}, {"Authorization": "Basic abc"},
                    {"Authorization": "Bearer "}, _auth("inventado")):  # fmt: skip
        r = client.get("/auth/me", headers=headers)
        assert r.status_code == 401, headers
        assert r.headers["www-authenticate"] == "Bearer"


def test_processor_token_only_identifies_itself(setup):
    client, _, _, proc = setup
    me = client.get("/auth/me", headers=_auth(proc))
    assert me.status_code == 200
    assert me.json()["session"] == {"kind": "processor", "expires_at": None}
    r = client.post("/auth/logout", headers=_auth(proc))
    assert r.status_code == 403
    assert "procesador" in r.json()["error"]


def test_bad_login_body_is_422(setup):
    client, _, _, _ = setup
    r = client.post("/auth/login", json={"username": "investigador"})
    assert r.status_code == 422
    assert r.json()["fields"] == [{"field": "password", "problem": "falta"}]


def test_passwords_and_tokens_never_reach_the_log(setup, caplog):
    client, _, _, _ = setup
    caplog.set_level(logging.DEBUG)
    _login(client, password="contraseña equivocada que no debe salir")
    token = _login(client).json()["token"]
    client.get("/auth/me", headers=_auth(token))
    assert "que no debe salir" not in caplog.text
    assert PW not in caplog.text
    assert token not in caplog.text


def test_every_route_except_health_and_login_requires_a_session(setup):
    """Recorre todas las rutas del esquema de la API: sin sesión, todas responden 401."""
    client, app, _, _ = setup
    checked = []
    for path, operations in app.openapi()["paths"].items():
        concrete = re.sub(r"\{[^}]+\}", "DOC-001", path)
        for method in operations:
            method = method.upper()
            if (method, path) in OPEN_ROUTES:
                continue
            r = client.request(method, concrete)
            assert r.status_code == 401, (method, path, r.status_code)
            checked.append((method, path))
    assert ("GET", "/auth/me") in checked and ("POST", "/auth/logout") in checked


def test_no_route_is_hidden_from_the_schema():
    """El recorrido anterior usa el esquema: una ruta con include_in_schema=False se lo saltaría."""
    project = Path(__file__).resolve().parents[2] / "src"
    hidden = [str(f.relative_to(project)) for f in project.rglob("*.py")
              if "include_in_schema" in f.read_text(encoding="utf-8")]  # fmt: skip
    assert hidden == [], f"Rutas ocultas del esquema: {hidden}"
