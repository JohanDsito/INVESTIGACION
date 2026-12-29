"""Entrada y cierre de sesión del programa del PC contra la API real (CLAUDE.md §20, tarea 4).

La API corre con uvicorn en un hilo, contra el clúster de prueba; ``processor.desktop.client`` le habla
por HTTP con la biblioteca estándar, como lo hará desde el PC del cliente.
"""

import socket
import threading
import time
import urllib.request

import psycopg
import pytest
import uvicorn

from api.auth import create_user
from api.db.config import connection_params
from api.web.app import create_app
from api.web.settings import Settings
from processor import __version__
from processor.desktop.client import LoginError, login, logout

pytestmark = pytest.mark.postgres

PW = "clave de prueba larga"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def api(migrated_db):
    port = _free_port()
    settings = Settings(database=connection_params(migrated_db), desktop_min_version=__version__,
                        desktop_guide_url="https://guia.example.org/programa")  # fmt: skip
    server = uvicorn.Server(uvicorn.Config(create_app(settings), host="127.0.0.1", port=port,
                                           log_level="warning", access_log=False))  # fmt: skip
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 20
    while not server.started:
        assert time.monotonic() < deadline, "la API no arrancó"
        time.sleep(0.05)
    with psycopg.connect(migrated_db) as conn:
        create_user(conn, "luis.caicedo", PW)
    try:
        yield {"url": f"http://127.0.0.1:{port}", "db": migrated_db}
    finally:
        server.should_exit = True
        thread.join(timeout=10)


def _rows(api, sql):
    with psycopg.connect(api["db"]) as conn:
        return conn.execute(sql).fetchall()


def test_login_gives_a_desktop_session_that_logout_revokes(api):
    session = login(api["url"], "luis.caicedo", PW, device_name="PORTATIL-DELL", app_version=__version__)
    assert session.username == "luis.caicedo" and session.api_url == api["url"]
    assert 89 <= (session.expires_at - session.expires_at.now(session.expires_at.tzinfo)).days <= 90
    assert _rows(api, "SELECT kind, label FROM admin.sessions WHERE revoked_at IS NULL") == [("desktop", "PORTATIL-DELL")]

    logout(api["url"], session.token, app_version=__version__)
    assert _rows(api, "SELECT count(*) FROM admin.sessions WHERE revoked_at IS NULL") == [(0,)]
    assert _rows(api, "SELECT action, detail->>'tipo' FROM admin.audit_log WHERE action IN ('login', 'logout') ORDER BY id") == [
        ("login", "desktop"), ("logout", "desktop")
    ]
    # Cerrar otra vez una sesión ya cerrada no es un error para el programa: ya no sirve.
    logout(api["url"], session.token, app_version=__version__)


def test_wrong_password_and_lockout_messages(api):
    with pytest.raises(LoginError, match="Usuario o contraseña incorrectos") as info:
        login(api["url"], "luis.caicedo", "mala clave larga", device_name="PC", app_version=__version__)
    assert info.value.status == 401
    for _ in range(4):
        with pytest.raises(LoginError):
            login(api["url"], "luis.caicedo", "mala clave larga", device_name="PC", app_version=__version__)
    with pytest.raises(LoginError, match="Espera 15 minutos") as info:
        login(api["url"], "luis.caicedo", PW, device_name="PC", app_version=__version__)
    assert info.value.status == 429


def test_an_old_version_cannot_log_in(api):
    with pytest.raises(LoginError, match="Hay una versión nueva del programa") as info:
        login(api["url"], "luis.caicedo", PW, device_name="PC", app_version="0.4.9")
    assert "https://guia.example.org/programa" in str(info.value) and info.value.status == 426


def test_unreachable_server_and_https_rule(api):
    with pytest.raises(LoginError, match="No se pudo conectar con el servidor"):
        login("http://127.0.0.1:9", "luis.caicedo", PW, device_name="PC", app_version=__version__)
    with pytest.raises(LoginError, match="https://"):
        login("http://api.example.org", "luis.caicedo", PW, device_name="PC", app_version=__version__)


def test_the_password_never_appears_in_the_error_messages(api):
    secret = "una contraseña que no debe salir"
    with pytest.raises(LoginError) as info:
        login(api["url"], "luis.caicedo", secret, device_name="PC", app_version=__version__)
    assert secret not in str(info.value)
    with urllib.request.urlopen(f"{api['url']}/health") as response:  # la API sigue bien
        assert response.status == 200
