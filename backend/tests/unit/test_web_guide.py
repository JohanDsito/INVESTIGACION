"""Guía del programa del PC del cliente en ``/guia-programa`` (CLAUDE.md §20, tarea 6).

Pública y sin sesión (el aviso «hay una versión nueva» del programa enlaza aquí), solo con la guía: sin
datos del servidor ni de usuarios, y sin que la indexen los buscadores. Sin base de datos.
"""

import fnmatch
import re
import tomllib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import api.web
from api.db.config import connection_params
from api.web.app import create_app
from api.web.settings import Settings

NO_DB = connection_params("postgresql://nadie@127.0.0.1:1/nada")
WEB = Path(api.web.__file__).parent
GUIDE = WEB / "guia"
BACKEND = Path(__file__).resolve().parents[2]


@pytest.fixture
def client():
    with TestClient(create_app(Settings(database=NO_DB), store=None)) as c:
        yield c


def _local_files(html: str) -> list[str]:
    return re.findall(r'(?:src|href)="(/guia-programa/archivos/[^"]+)"', html)


def test_the_guide_is_public_and_not_indexed(client):
    r = client.get("/guia-programa")  # sin sesión
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    assert r.headers["x-robots-tag"] == "noindex, nofollow"
    assert '<meta name="robots" content="noindex, nofollow">' in r.text
    assert r.headers["cache-control"] == "no-store" and "default-src 'self'" in r.headers["content-security-policy"]
    assert "Enviar a mi biblioteca" in r.text and '<html lang="es">' in r.text


def test_its_style_and_pictures_are_served_and_not_indexed(client):
    html = client.get("/guia-programa").text
    files = _local_files(html)
    assert any(f.endswith(".css") for f in files) and sum(f.endswith(".png") for f in files) >= 10
    for path in files:
        r = client.get(path)
        assert r.status_code == 200, path
        assert r.headers["x-robots-tag"] == "noindex, nofollow", path
        expected = "text/css" if path.endswith(".css") else "image/png"
        assert r.headers["content-type"].startswith(expected), path


def test_every_picture_says_what_it_shows(client):
    images = re.findall(r"<img\b[^>]*>", client.get("/guia-programa").text)
    assert images
    for tag in images:
        alt = re.search(r'alt="([^"]*)"', tag)
        assert alt and len(alt.group(1)) > 10, tag
        assert re.search(r'width="\d+"', tag) and re.search(r'height="\d+"', tag), tag  # sin saltos al cargar


def test_no_inline_code_or_styles_so_the_strict_policy_holds(client):
    html = client.get("/guia-programa").text
    assert "<script" not in html and "<style" not in html and " style=" not in html
    assert not re.search(r"\son[a-z]+=", html)


def test_no_server_or_user_data(client):
    html = client.get("/guia-programa").text
    for forbidden in ("onrender.com", "supabase", "backblaze", "127.0.0.1", "localhost", "172.", "192.168.",
                      "DOC-90", "@", "Bearer", "token", "luis.caicedo", "usernormal"):  # fmt: skip
        assert forbidden.lower() not in html.lower(), forbidden


def test_guide_files_cannot_escape_their_folder(client):
    for path in ("/guia-programa/archivos/../app.py", "/guia-programa/archivos/..%2fapp.py",
                 "/guia-programa/archivos/%2e%2e/settings.py"):  # fmt: skip
        r = client.get(path)
        assert r.status_code == 404 or "def " not in r.text, path


def test_every_guide_file_goes_into_the_installed_package():
    # Render instala ``pip install ./backend`` (no editable): la guía debe ir como datos del paquete.
    config = tomllib.loads((BACKEND / "pyproject.toml").read_text(encoding="utf-8"))
    patterns = config["tool"]["setuptools"]["package-data"]["api.web"]
    files = [p.relative_to(WEB).as_posix() for p in GUIDE.rglob("*") if p.is_file()]
    assert files
    for name in files:
        assert any(fnmatch.fnmatch(name, pattern) and "/" not in name[len(pattern.rsplit("/", 1)[0]) + 1:]
                   for pattern in patterns), name  # fmt: skip
