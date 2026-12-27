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


def build_document(
    sha256: str = "a" * 64, doc_id: str | None = "DOC-900", n_pages: int = 3
) -> dict:
    """JSON sintético con la forma exacta del procesador (esquema 1.0), sin material del cliente.

    Página n: impresa n + 10 (alta). Un fragmento por página y otro que cruza de la 1 a la 2.
    """
    pages = []
    for n in range(1, n_pages + 1):
        clean = f"Texto limpio de la página {n} sobre la sociología reflexiva y la evaluación."
        pages.append({
            "pdf_page": n, "width": 420.0, "height": 595.0,
            "text_layer": {"status": "text", "visible_chars": 120, "word_ratio": 0.95},
            "text_source": "pdf_text_layer",
            "lines": [{"text": str(n + 10), "top": 0.05, "bottom": 0.07, "left": 0.1, "right": 0.2},
                      {"text": clean, "top": 0.1, "bottom": 0.12, "left": 0.1, "right": 0.9}],
            "ocr": None,
            "printed": {"page": str(n + 10), "value": n + 10, "style": "arabic", "confidence": "high",
                        "needs_review": False, "raw": str(n + 10), "source_line": 0},
            "clean": {"text": clean, "removed": [{"line": 0, "reason": "page_number_line"}],
                      "ends_with_hyphen": False},
        })  # fmt: skip
    chunks = []
    for n in range(1, n_pages + 1):
        text = pages[n - 1]["clean"]["text"]
        chunks.append({
            "chunk_id": f"{doc_id or sha256[:12]}-{n:05d}", "index": n, "text": text, "overlap_prev": 0,
            "pdf_page_start": n, "pdf_page_end": n,
            "printed_page_start": str(n + 10), "printed_page_end": str(n + 10),
            "printed_confidence_start": "high", "printed_confidence_end": "high",
            "page_spans": [{"pdf_page": n, "char_start": 0, "char_end": len(text),
                            "line_start": 1, "line_end": 1}],
        })  # fmt: skip
    if n_pages >= 2:
        first, second = pages[0]["clean"]["text"], pages[1]["clean"]["text"]
        chunks.append({
            "chunk_id": f"{doc_id or sha256[:12]}-{n_pages + 1:05d}", "index": n_pages + 1,
            "text": first[-20:] + " " + second[:20], "overlap_prev": 0,
            "pdf_page_start": 1, "pdf_page_end": 2,
            "printed_page_start": "11", "printed_page_end": "12",
            "printed_confidence_start": "high", "printed_confidence_end": "high",
            "page_spans": [
                {"pdf_page": 1, "char_start": len(first) - 20, "char_end": len(first),
                 "line_start": 1, "line_end": 1},
                {"pdf_page": 2, "char_start": 0, "char_end": 20, "line_start": 1, "line_end": 1},
            ],
        })  # fmt: skip
    return {
        "schema_version": "1.0",
        "processor_version": "0.1.0",
        "document": {
            "doc_id": doc_id, "source_file": "sintetico.pdf", "sha256": sha256, "page_count": n_pages,
            "printed_page_summary": {"high": n_pages, "inferred": 0, "manual": 0, "none": 0,
                                     "needs_review": 0},
        },
        "config": {"ocr_lang": "spa+eng+fra", "ocr_dpi": 300, "min_chars": 10, "min_word_ratio": 0.6,
                   "chunk_target_chars": 1000, "chunk_overlap_chars": 200},
        "manual_rules": [],
        "pages": pages,
        "chunks": chunks,
    }  # fmt: skip


CODE_HEADERS = (
    "Código", "Categoría", "Definición operacional", "Evidencia mínima", "Codificar cuando...",
    "No codificar cuando...", "Error/prohibición", "Estatus permitidos", "Hoja principal",
    "Fundamento teórico",
)  # fmt: skip
LIST_HEADERS = ("EstadoCodificacion", "FuentePrimaria", "NaturalezaFuente", "EstatutoEvidencia",
                "DecisionHipotesis", "UmbralCumplido", "NivelCerteza", "TipoRelacion",
                "RiesgoEpistemologico")  # fmt: skip


# Tabla inventada de la hoja «00 Manual Uso» (estatutos de evidencia y subtipos). Los textos
# reales son material del cliente: aquí solo los códigos, que ya están en la hoja 12.
STATUS_TITLE = "4. Estatuto epistemológico de la evidencia y subtipos operativos"
STATUS_HEADERS = ("Código", "Categoría", "Definición operacional", "Uso")
SYNTHETIC_STATUSES = tuple(
    (code, f"Estatuto de prueba {code}", f"Definición de {code}", f"Uso de {code}")
    for code in ("ED", "ES", "EC", "IR", "HP", "EN", "NA")
) + (("EC-T", "Subtipo de EC: prueba temporal", "Definición de EC-T", None),)


def synthetic_code(code: str) -> tuple:
    """Fila inventada de la hoja 02 (los códigos reales son material del cliente)."""
    return (code, f"Categoría {code}", f"Definición de {code}", f"Evidencia mínima de {code}",
            f"Codificar {code} cuando…", f"No codificar {code} cuando…", "Ninguno",
            "ED, ES", "09", f"Fundamento de {code}")  # fmt: skip



@pytest.fixture
def code_row():
    return synthetic_code


@pytest.fixture
def status_rows():
    """Filas inventadas de la tabla de estatutos de la hoja 00 (código, categoría, definición, uso)."""
    return [tuple(r) for r in SYNTHETIC_STATUSES]


def build_matrix(
    path,
    docs=(),
    evids=(),
    sheets=("01 Matriz Maestra", "09 Registro Evidencias"),
    codes=None,
    risks=None,
    statuses="default",
):
    """Matriz mínima con la forma de la real: encabezados en la fila 3, datos desde la 4.

    Con ``codes`` (filas de 10 valores) se añade la hoja 02; con ``risks``, la hoja 12 (fila 1
    de identificadores, valores desde la fila 2, como en la matriz real). Con ``codes``, también
    la hoja 00 con la tabla de estatutos (``statuses``: filas de 4 valores; ``None``, sin hoja 00).
    """
    from openpyxl import Workbook

    wb = Workbook()
    wb.remove(wb.active)
    for name in sheets:
        ws = wb.create_sheet(name)
        ws["A1"] = "Título de la hoja"
        ws["A3"] = "EVID_ID" if name.startswith("09") else "DOC_ID"
    if "01 Matriz Maestra" in sheets:
        for i, value in enumerate(docs, start=4):
            wb["01 Matriz Maestra"].cell(row=i, column=1, value=value)
    if "09 Registro Evidencias" in sheets:
        for i, value in enumerate(evids, start=4):
            wb["09 Registro Evidencias"].cell(row=i, column=1, value=value)
            wb["09 Registro Evidencias"].cell(row=i, column=3, value=f'=IF($B{i}="","",1)')
    if codes is not None:
        ws = wb.create_sheet("02 Libro Codigos")
        ws["A1"] = "LIBRO DE CÓDIGOS"
        for col, header in enumerate(CODE_HEADERS, start=1):
            ws.cell(row=3, column=col, value=header)
        for row, values in enumerate(codes, start=4):
            for col, value in enumerate(values or (), start=1):  # None = fila vacía
                ws.cell(row=row, column=col, value=value)
    if statuses == "default":
        statuses = SYNTHETIC_STATUSES if codes is not None else None
    if statuses is not None:
        ws = wb.create_sheet("00 Manual Uso", 0)
        ws["A1"] = "Manual de prueba"
        ws["A6"] = "Otra tabla"  # columnas vecinas con datos, como en la real
        ws["E4"] = STATUS_TITLE  # la tabla se busca por su título, no por la letra
        for col, header in enumerate(STATUS_HEADERS, start=5):
            ws.cell(row=5, column=col, value=header)
        for row, values in enumerate(statuses, start=6):
            for col, value in enumerate(values, start=5):
                ws.cell(row=row, column=col, value=value)
    if risks is not None:
        ws = wb.create_sheet("12 Listas Validacion")
        for col, header in enumerate(LIST_HEADERS, start=1):
            ws.cell(row=1, column=col, value=header)
        risk_col = LIST_HEADERS.index("RiesgoEpistemologico") + 1
        for row, value in enumerate(risks, start=2):
            ws.cell(row=row, column=risk_col, value=value)
            ws.cell(row=row, column=1, value="otra lista")  # columnas vecinas con datos
    wb.save(path)
    return path



@pytest.fixture
def make_matrix():
    return build_matrix


@pytest.fixture
def make_document():
    return build_document


UNREADABLE_ERROR = "Página 3: el texto de PDFium no coincide con sus caracteres"


def with_unreadable_page(data: dict, source: str) -> dict:
    """La página 3 del documento sintético, rehecha con OCR ('ocr') o fallida ('none')."""
    data["schema_version"] = "1.1"
    data["processor_version"] = "0.2.0"
    for page in data["pages"]:
        page["extraction_error"] = None
    page = data["pages"][2]
    page.update(text_source=source, extraction_error=UNREADABLE_ERROR)
    page["text_layer"] = {"status": "unreadable", "visible_chars": 0, "word_ratio": None}
    if source == "none":
        page.update(lines=[], ocr=None)
        page["printed"] = {"page": None, "value": None, "style": None, "confidence": "none",
                           "needs_review": True, "raw": None, "source_line": None}  # fmt: skip
        page["clean"] = {"text": "", "removed": [], "ends_with_hyphen": False}
        data["chunks"] = [c for c in data["chunks"] if all(s["pdf_page"] != 3 for s in c["page_spans"])]
        for i, chunk in enumerate(data["chunks"], start=1):
            chunk["index"] = i
    else:
        page["ocr"] = {"lang": "spa", "dpi": 300, "image_width": 10, "image_height": 20, "words": []}
    return data


@pytest.fixture
def unreadable_page():
    return with_unreadable_page


def build_ocr_document(make_document, review_page: int | None = 2, schema: str = "1.2", trimmed: bool = False) -> dict:
    """Documento sintético cuyas páginas pasaron por OCR; `review_page` quedó con líneas sin leer."""
    data = make_document()
    data["schema_version"] = schema
    data["processor_version"] = "0.3.0"
    for page in data["pages"]:
        review = page["pdf_page"] == review_page
        page.update(text_source="ocr", extraction_error=None)
        page["ocr"] = {"lang": "spa", "dpi": 200, "image_width": 10, "image_height": 20,
                       "mean_conf": 90.0, "unread_lines": [[0.2, 0.25]] if review else [],
                       "needs_review": review}  # fmt: skip
        if not trimmed:
            page["ocr"]["words"] = []
    return data


@pytest.fixture
def ocr_document():
    return build_ocr_document


@pytest.fixture
def migrated_db(empty_db):
    """URL de una base vacía con todas las migraciones del repositorio aplicadas."""
    import psycopg

    from api.db.migrate import apply_migrations

    with psycopg.connect(empty_db) as conn:
        apply_migrations(conn, MIGRATIONS_DIR)
    return empty_db


# --- JSON reales de los dos libros, generados con el procesador -----------------------------

FIXTURES_DIR = REPO_ROOT / "fixtures"
BOOKS = {
    "respuestas": ("1. C. Bourdieu_respuestas_por_una_antropologia.pdf", "DOC-901"),
    "oficio": ("El_oficio_de_sociologo_Bourdieu_Passeron.pdf", "DOC-902"),
}


@pytest.fixture(scope="session")
def book_json(request: pytest.FixtureRequest):
    """Devuelve una función ``nombre -> ruta del JSON`` de un libro de fixtures/.

    El JSON se genera con ``python -m processor procesar`` en la caché de pytest (no se
    versiona: contiene texto con derechos de autor) y se reutiliza entre ejecuciones; el
    procesador reanuda desde su carpeta de trabajo, así que repetir es rápido.
    """
    out_dir = request.config.cache.mkdir("processor_json")
    made: dict[str, Path] = {}

    def get(name: str) -> Path:
        if name in made:
            return made[name]
        filename, doc_id = BOOKS[name]
        pdf = FIXTURES_DIR / filename
        if not pdf.is_file():
            pytest.skip(f"Falta fixtures/{filename} (material del cliente, no versionado).")
        target = out_dir / f"{pdf.stem}.json"
        env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        result = subprocess.run(
            [sys.executable, "-m", "processor", "procesar", str(pdf),
             "--salida", str(out_dir), "--doc-id", doc_id],
            capture_output=True, text=True, encoding="utf-8", env=env, timeout=900,
        )
        if result.returncode != 0:
            pytest.skip(f"No se pudo procesar {filename}: {result.stderr.strip()[-300:]}")
        made[name] = target
        return target

    return get


_REPORTS = pytest.StashKey[dict[str, list[str]]]()
SEARCH_SECTION = "Búsqueda en español: pares de prueba"
SIZE_SECTION = "Espacio: medición con los dos libros"
VERIFY_SECTION = "Verificador de citas: calibración de umbrales"
TIMING_SECTION = "Tiempos de respuesta con 15.000 páginas simuladas"


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--medir-tiempos", action="store_true", default=False,
        help="Mide los tiempos de búsqueda y verificación con 15.000 páginas simuladas (3–4 min).",
    )  # fmt: skip
    parser.addoption(
        "--almacenamiento-real", action="store_true", default=False,
        help="Prueba con el bucket real (variables STORAGE_*); la API y la base son locales (~6 min).",
    )  # fmt: skip


def pytest_configure(config: pytest.Config) -> None:
    config.stash[_REPORTS] = {SEARCH_SECTION: [], SIZE_SECTION: [], VERIFY_SECTION: [], TIMING_SECTION: []}


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    optional = [
        ("timing", "--medir-tiempos", "medición de tiempos: se activa con --medir-tiempos"),
        ("real_storage", "--almacenamiento-real", "bucket real: se activa con --almacenamiento-real"),
    ]
    for marker, option, reason in optional:
        if config.getoption(option):
            continue
        skip = pytest.mark.skip(reason=reason)
        for item in items:
            if marker in item.keywords:
                item.add_marker(skip)


@pytest.fixture
def search_report(request: pytest.FixtureRequest) -> list[str]:
    """Líneas que se muestran al final de pytest, en la sección "Búsqueda en español"."""
    return request.config.stash[_REPORTS][SEARCH_SECTION]


@pytest.fixture(scope="session")
def size_report(request: pytest.FixtureRequest) -> list[str]:
    """Líneas que se muestran al final de pytest, en la sección "Espacio"."""
    return request.config.stash[_REPORTS][SIZE_SECTION]


@pytest.fixture(scope="session")
def verify_report(request: pytest.FixtureRequest) -> list[str]:
    """Líneas que se muestran al final de pytest, en la sección "Verificador de citas"."""
    return request.config.stash[_REPORTS][VERIFY_SECTION]


@pytest.fixture(scope="session")
def timing_report(request: pytest.FixtureRequest) -> list[str]:
    """Líneas que se muestran al final de pytest, en la sección "Tiempos de respuesta"."""
    return request.config.stash[_REPORTS][TIMING_SECTION]


def pytest_terminal_summary(terminalreporter, exitstatus, config: pytest.Config) -> None:
    for section, lines in config.stash.get(_REPORTS, {}).items():
        if lines:
            terminalreporter.section(section)
            for line in lines:
                terminalreporter.write_line(line)
