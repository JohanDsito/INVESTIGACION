"""Clúster PostgreSQL desechable para las pruebas.

Las pruebas nunca tocan el servicio PostgreSQL instalado ni Supabase: crean un clúster
nuevo con ``initdb`` en una carpeta temporal, lo arrancan en un puerto libre y lo borran
al terminar. Cada prueba recibe una base de datos vacía propia.

Los programas se buscan en ``PG_BIN``, en el PATH y en ``C:\\Program Files\\PostgreSQL\\<versión>\\bin``.
Si no se encuentran, las pruebas marcadas ``postgres`` se omiten con un aviso.
"""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
MIGRATIONS_DIR = REPO_ROOT / "db" / "migrations"

_EXE = ".exe" if sys.platform == "win32" else ""

# Clasificación de caracteres UTF-8 real, como en Supabase (C.UTF-8). Con LC_CTYPE "C",
# PostgreSQL trata todo carácter no ASCII como letra: "«la", "¡si" y "educaciÓn" quedarían
# indexados así. El orden de texto (LC_COLLATE) se deja en C.
_UTF8_CTYPE = "en-US" if sys.platform == "win32" else "C.UTF-8"


def _version_key(path: Path) -> tuple[int, str]:
    name = path.parent.name
    return (int(name), name) if name.isdigit() else (-1, name)


def find_pg_bindir() -> Path | None:
    candidates: list[Path] = []
    if os.environ.get("PG_BIN"):
        candidates.append(Path(os.environ["PG_BIN"]))
    found = shutil.which("pg_ctl")
    if found:
        candidates.append(Path(found).parent)
    base = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "PostgreSQL"
    if base.is_dir():
        candidates.extend(sorted(base.glob("*/bin"), key=_version_key, reverse=True))
    for directory in candidates:
        if (directory / f"initdb{_EXE}").is_file() and (directory / f"pg_ctl{_EXE}").is_file():
            return directory
    return None


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@dataclass(frozen=True)
class PgCluster:
    bindir: Path
    port: int

    def url(self, dbname: str = "postgres", password: str | None = None) -> str:
        user = "postgres" if password is None else f"postgres:{password}"
        return f"postgresql://{user}@127.0.0.1:{self.port}/{dbname}"


@pytest.fixture(scope="session")
def pg_cluster(tmp_path_factory: pytest.TempPathFactory):
    bindir = find_pg_bindir()
    if bindir is None:
        pytest.skip("No se encontraron initdb/pg_ctl de PostgreSQL (definir PG_BIN).")
    root = tmp_path_factory.mktemp("pgcluster")
    data = root / "data"
    log = root / "postgres.log"
    subprocess.run(
        [str(bindir / f"initdb{_EXE}"), "-D", str(data), "-U", "postgres",
         "-A", "trust", "-E", "UTF8", "--locale=C", f"--lc-ctype={_UTF8_CTYPE}"],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    port = _free_port()
    pg_ctl = str(bindir / f"pg_ctl{_EXE}")
    # Sin tuberías: en Windows el servidor hereda los descriptores y pg_ctl no volvería.
    started = subprocess.run(
        [pg_ctl, "-D", str(data), "-l", str(log), "-w", "-t", "60",
         "-o", f"-p {port} -c listen_addresses=127.0.0.1", "start"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    if started.returncode != 0:
        detail = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
        pytest.fail(f"No arrancó el clúster de prueba:\n{detail}")
    try:
        yield PgCluster(bindir=bindir, port=port)
    finally:
        subprocess.run(
            [pg_ctl, "-D", str(data), "-m", "fast", "-w", "stop"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        shutil.rmtree(root, ignore_errors=True)


@pytest.fixture
def empty_db(pg_cluster: PgCluster):
    """URL de una base de datos vacía y nueva, que se borra después de la prueba."""
    import psycopg

    name = f"t_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(pg_cluster.url(), autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{name}" TEMPLATE template0 ENCODING \'UTF8\'')
    try:
        yield pg_cluster.url(name)
    finally:
        with psycopg.connect(pg_cluster.url(), autocommit=True) as admin:
            admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


@pytest.fixture
def migrations_dir(tmp_path: Path):
    """Carpeta vacía para escribir migraciones de ejemplo."""
    directory = tmp_path / "migrations"
    directory.mkdir()
    return directory


def write_migration(directory: Path, filename: str, sql: str) -> Path:
    path = directory / filename
    path.write_text(sql, encoding="utf-8", newline="\n")
    return path


@pytest.fixture
def write_sql():
    return write_migration


_SEARCH_REPORT = pytest.StashKey[list[str]]()


def pytest_configure(config: pytest.Config) -> None:
    config.stash[_SEARCH_REPORT] = []


@pytest.fixture
def search_report(request: pytest.FixtureRequest) -> list[str]:
    """Líneas que se muestran al final de pytest, en la sección "Búsqueda en español"."""
    return request.config.stash[_SEARCH_REPORT]


def pytest_terminal_summary(terminalreporter, exitstatus, config: pytest.Config) -> None:
    lines = config.stash.get(_SEARCH_REPORT, [])
    if lines:
        terminalreporter.section("Búsqueda en español: pares de prueba")
        for line in lines:
            terminalreporter.write_line(line)
