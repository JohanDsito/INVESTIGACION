"""La API sirve la interfaz (Paso 4, tarea 3): página, archivos y cabeceras de seguridad.

Sin base de datos: solo se piden rutas que no la usan.
"""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.db.config import ConfigError, connection_params
from api.web.app import create_app
from api.web.settings import Settings, find_frontend, load_settings

INDEX = '<!doctype html><html lang="es"><body><div id="root"></div><script type="module" src="/assets/app-1.js"></script></body></html>'
NO_DB = connection_params("postgresql://nadie@127.0.0.1:1/nada")


@pytest.fixture
def dist(tmp_path: Path) -> Path:
    folder = tmp_path / "frontend" / "dist"
    (folder / "assets").mkdir(parents=True)
    (folder / "index.html").write_text(INDEX, encoding="utf-8")
    (folder / "assets" / "app-1.js").write_text("console.log('hola');", encoding="utf-8")
    return folder


def _client(frontend_dir: Path | None, **extra) -> TestClient:
    return TestClient(create_app(Settings(database=NO_DB, frontend_dir=frontend_dir, **extra), store=None))


def test_root_serves_the_interface_without_cache(dist):
    with _client(dist) as client:
        r = client.get("/")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/html")
    assert r.text == INDEX
    assert r.headers["cache-control"] == "no-store"


def test_assets_are_served_and_cached_because_their_name_changes_with_each_build(dist):
    with _client(dist) as client:
        r = client.get("/assets/app-1.js")
        missing = client.get("/assets/no-existe.js")
    assert r.status_code == 200
    assert "javascript" in r.headers["content-type"]
    assert r.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert missing.status_code == 404
    assert missing.headers["cache-control"] == "no-store"


def test_assets_cannot_escape_their_folder(dist):
    (dist.parent / "secreto.txt").write_text("no", encoding="utf-8")
    with _client(dist) as client:
        for path in ("/assets/../index.html", "/assets/..%2f..%2fsecreto.txt", "/assets/%2e%2e/%2e%2e/secreto.txt"):
            r = client.get(path)
            assert r.status_code == 404 or r.text != "no", path


def test_security_headers_on_every_response(dist):
    with _client(dist) as client:
        responses = [client.get("/"), client.get("/assets/app-1.js"), client.get("/no-existe")]
    for r in responses:
        csp = r.headers["content-security-policy"]
        for directive in ("default-src 'self'", "script-src 'self'", "style-src 'self'", "connect-src 'self'",
                          "object-src 'none'", "base-uri 'none'", "frame-ancestors 'none'"):  # fmt: skip
            assert directive in csp
        assert "unsafe-inline" not in csp and "unsafe-eval" not in csp
        assert r.headers["x-content-type-options"] == "nosniff"
        assert r.headers["referrer-policy"] == "no-referrer"
        assert r.headers["x-frame-options"] == "DENY"
        assert "camera=()" in r.headers["permissions-policy"]
        assert r.headers["cross-origin-opener-policy"] == "same-origin"


def test_hsts_only_behind_https(dist):
    with _client(dist) as client:
        plain = client.get("/")
        https = client.get("/", headers={"X-Forwarded-Proto": "https"})
    assert "strict-transport-security" not in plain.headers
    assert https.headers["strict-transport-security"] == "max-age=31536000"


def test_without_the_built_interface_root_is_404_and_the_api_still_works():
    with _client(None) as client:
        r = client.get("/")
        assert r.status_code == 404
        assert r.json() == {"error": "No existe esa dirección."}
        assert client.get("/assets/app-1.js").status_code == 404


def test_api_paths_are_not_taken_by_the_interface(dist):
    with _client(dist) as client:
        r = client.get("/evidencias")  # una ruta que no existe no devuelve la página
    assert r.status_code == 404
    assert r.headers["content-type"].startswith("application/json")


def test_find_frontend_looks_in_the_folder_and_its_parent(tmp_path, dist):
    root = dist.parent.parent
    assert find_frontend(root) == dist
    (root / "backend").mkdir()
    assert find_frontend(root / "backend") == dist
    assert find_frontend(tmp_path / "otra" / "mas") is None  # dos carpetas más abajo: no se busca
    (dist / "index.html").unlink()
    assert find_frontend(root) is None


def test_frontend_dir_from_the_environment(tmp_path, dist):
    env = {"DATABASE_URL": "postgresql://nadie@127.0.0.1:1/nada", "FRONTEND_DIR": str(dist)}
    assert load_settings(env, env_file=tmp_path / "no.env").frontend_dir == dist
    env["FRONTEND_DIR"] = str(tmp_path / "vacia")
    with pytest.raises(ConfigError, match="FRONTEND_DIR"):
        load_settings(env, env_file=tmp_path / "no.env")
