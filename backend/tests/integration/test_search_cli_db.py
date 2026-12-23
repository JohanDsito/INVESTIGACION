"""Comandos ``buscar`` y ``verificar`` de ``python -m api.db`` (tarea 8 del Paso 3).

Se ejecutan como lo haría el desarrollador (subproceso). Documentos sintéticos y, aparte, los
dos libros de ``fixtures/`` (las frases se toman del JSON al ejecutar).
"""

import os
import subprocess
import sys
import uuid
from pathlib import Path

import psycopg
import pytest

from api.db.load_json import load_document, read_document
from api.db.migrate import apply_migrations

MIGRATIONS_DIR = Path(__file__).resolve().parents[3] / "db" / "migrations"

P1 = ("La reforma educativa de 1994 reorganizó el sistema escolar colombiano y fijó nuevos fines "
      "para la escuela pública. Los maestros recibieron la noticia con desconfianza.")  # fmt: skip
P2 = ("La evaluación de la calidad se convirtió desde entonces en una obsesión administrativa, "
      "medida con pruebas estandarizadas que pocas veces consultaron a los docentes.")  # fmt: skip


def _run(args, cwd, database_url=None):
    env = {k: v for k, v in os.environ.items() if k != "DATABASE_URL"}
    env["PYTHONIOENCODING"] = "utf-8"
    if database_url is not None:
        env["DATABASE_URL"] = database_url
    return subprocess.run(
        [sys.executable, "-m", "api.db", *args],
        cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8", timeout=300,
    )  # fmt: skip


def _doc(make_document, doc_id, sha_char, pages):
    """Un fragmento por página; página n impresa n + 10 (alta)."""
    data = make_document(sha256=sha_char * 64, doc_id=doc_id, n_pages=len(pages))
    data["chunks"] = []
    for i, text in enumerate(pages):
        page = data["pages"][i]
        page["clean"]["text"] = text
        n = i + 1
        data["chunks"].append({
            "chunk_id": f"{doc_id}-{n:05d}", "index": n, "text": text, "overlap_prev": 0,
            "pdf_page_start": n, "pdf_page_end": n,
            "printed_page_start": page["printed"]["page"], "printed_page_end": page["printed"]["page"],
            "printed_confidence_start": page["printed"]["confidence"],
            "printed_confidence_end": page["printed"]["confidence"],
            "page_spans": [{"pdf_page": n, "char_start": 0, "char_end": len(text), "line_start": 1, "line_end": 1}],
        })  # fmt: skip
    return data


@pytest.fixture
def db(migrated_db, make_document):
    with psycopg.connect(migrated_db) as conn:
        load_document(conn, _doc(make_document, "DOC-100", "a", [P1, P2]))
        (gid,) = conn.execute("INSERT INTO synonym_groups (label) VALUES ('prueba') RETURNING id").fetchone()
        for term in ("calidad", "eficiencia interna"):
            conn.execute("INSERT INTO synonym_terms (group_id, term) VALUES (%s, %s)", (gid, term))
    return migrated_db


# --- buscar ------------------------------------------------------------------------------------


@pytest.mark.postgres
def test_buscar_shows_the_hit_with_its_page_and_highlight(db, tmp_path):
    result = _run(["buscar", "sistema escolar"], tmp_path, db)
    assert result.returncode == 0, result.stderr
    out = result.stdout
    assert "Consulta: sistema escolar" in out
    assert "DOC-100-00001 · p. 11 · coincidencia exacta" in out
    assert "**sistema** **escolar**" in out
    assert "Coincidencias por palabras: 1 fragmento(s)" in out


@pytest.mark.postgres
def test_buscar_reports_synonyms_and_can_turn_them_off(db, tmp_path):
    on = _run(["buscar", "calidad"], tmp_path, db)
    assert on.returncode == 0, on.stderr
    assert "Sinónimos: «calidad»: también se buscó «eficiencia interna»" in on.stdout

    off = _run(["buscar", "calidad", "--sin-sinonimos"], tmp_path, db)
    assert off.returncode == 0, off.stderr
    assert "Sinónimos: desactivados." in off.stdout
    assert "también se buscó" not in off.stdout


@pytest.mark.postgres
def test_buscar_phrase_exclusion_and_approximate(db, tmp_path):
    phrase = _run(["buscar", "«escuela pública»"], tmp_path, db)
    assert phrase.returncode == 0, phrase.stderr
    assert "p. 11" in phrase.stdout

    excluded = _run(["buscar", "reforma -maestros"], tmp_path, db)
    assert excluded.returncode == 0, excluded.stderr
    assert "Sin resultados." in excluded.stdout

    typo = _run(["buscar", "obsesion administratiba"], tmp_path, db)  # sin coincidencia por palabras
    assert typo.returncode == 0, typo.stderr
    assert "p. 12 · aproximada · parecido" in typo.stdout

    exact_only = _run(["buscar", "obsesion administratiba", "--sin-aproximada"], tmp_path, db)
    assert "búsqueda aproximada desactivada" in exact_only.stdout
    assert "Sin resultados." in exact_only.stdout


@pytest.mark.postgres
def test_buscar_full_approximate_needs_a_document(db, tmp_path):
    no_doc = _run(["buscar", "obsesion administratiba", "--aproximada-completa"], tmp_path, db)
    assert no_doc.returncode == 1 and "elige uno o más documentos" in no_doc.stderr
    assert "Traceback" not in no_doc.stderr
    with_doc = _run(["buscar", "obsesion administratiba", "--aproximada-completa", "--sin-aproximada",
                     "--doc", "DOC-100"], tmp_path, db)  # fmt: skip
    assert with_doc.returncode == 0, with_doc.stderr
    assert "aproximada · parecido" in with_doc.stdout


@pytest.mark.postgres
def test_buscar_errors_are_in_spanish(db, tmp_path):
    only_excluded = _run(["buscar", "--", "-reforma"], tmp_path, db)
    assert only_excluded.returncode == 1
    assert "las exclusiones solas no bastan" in only_excluded.stderr

    unknown_doc = _run(["buscar", "reforma", "--doc", "DOC-999"], tmp_path, db)
    assert unknown_doc.returncode == 1
    assert "DOC-999" in unknown_doc.stderr

    bad_limit = _run(["buscar", "reforma", "--limite", "0"], tmp_path, db)
    assert bad_limit.returncode == 1
    assert "--limite" in bad_limit.stderr

    for r in (only_excluded, unknown_doc, bad_limit):
        assert "Traceback" not in r.stderr


@pytest.mark.postgres
def test_buscar_filters_by_document(db, tmp_path):
    result = _run(["buscar", "reforma", "--doc", "doc-100"], tmp_path, db)
    assert result.returncode == 0, result.stderr
    assert "documentos: DOC-100" in result.stdout


@pytest.mark.postgres
def test_buscar_without_migrations_says_how_to_fix_it(empty_db, tmp_path):
    result = _run(["buscar", "reforma"], tmp_path, empty_db)
    assert result.returncode == 1
    assert "migrar" in result.stderr
    assert "Traceback" not in result.stderr


# --- verificar ---------------------------------------------------------------------------------


@pytest.mark.postgres
def test_verificar_finds_a_copied_quote(db, tmp_path):
    quote = "reorganizó el sistema escolar colombiano y fijó nuevos fines para la escuela pública"
    result = _run(["verificar", quote], tmp_path, db)
    assert result.returncode == 0, result.stderr
    assert "Veredicto: coincide · parecido 100,0 %" in result.stdout
    assert "DOC-100 · p. 11 · parecido 100,0 %" in result.stdout


@pytest.mark.postgres
def test_verificar_reads_the_quote_from_a_file(db, tmp_path):
    path = tmp_path / "cita.txt"
    path.write_text('“La evaluación de la calidad se convirtió desde entonces en una obsesión administrativa”\n',
                    encoding="utf-8")  # fmt: skip
    result = _run(["verificar", "--archivo", str(path)], tmp_path, db)
    assert result.returncode == 0, result.stderr
    assert "DOC-100 · p. 12" in result.stdout
    assert "Veredicto: coincide ·" in result.stdout


@pytest.mark.postgres
def test_verificar_invented_quote_is_not_found(db, tmp_path):
    quote = "Los inspectores escolares visitaban las escuelas rurales dos veces al año"
    result = _run(["verificar", quote], tmp_path, db)
    assert result.returncode == 0, result.stderr
    assert "no encontrada: no verificada" in result.stdout
    assert "Ninguna aparición llega al 75 %." in result.stdout


def test_verificar_input_errors_fail_before_connecting(tmp_path):
    unreachable = "postgresql://x@127.0.0.1:1/x?connect_timeout=1"
    empty = _run(["verificar", "...", ], tmp_path, unreachable)
    assert empty.returncode == 1 and "Escribe la cita" in empty.stderr

    missing = _run(["verificar", "--archivo", str(tmp_path / "no_existe.txt")], tmp_path, unreachable)
    assert missing.returncode == 1 and "No existe el archivo" in missing.stderr

    (tmp_path / "c.txt").write_text("una cita", encoding="utf-8")
    both = _run(["verificar", "otra", "--archivo", str(tmp_path / "c.txt")], tmp_path, unreachable)
    assert both.returncode == 1 and "no las dos cosas" in both.stderr

    (tmp_path / "latin1.txt").write_bytes("educación".encode("latin-1"))
    latin1 = _run(["verificar", "--archivo", str(tmp_path / "latin1.txt")], tmp_path, unreachable)
    assert latin1.returncode == 1 and "UTF-8" in latin1.stderr

    for r in (empty, missing, both, latin1):
        assert "No se pudo conectar" not in r.stderr
        assert "Traceback" not in r.stderr


# --- Con los libros (criterios de aceptación 1 y 2, desde la línea de comandos) ----------------


@pytest.fixture(scope="module")
def books(pg_cluster, book_json):
    data = {name: read_document(book_json(name)) for name in ("respuestas", "oficio")}
    name = f"t_cli_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(pg_cluster.url(), autocommit=True) as admin:
        admin.execute(f"CREATE DATABASE \"{name}\" TEMPLATE template0 ENCODING 'UTF8'")
    try:
        with psycopg.connect(pg_cluster.url(name)) as conn:
            apply_migrations(conn, MIGRATIONS_DIR)
            for d in data.values():
                load_document(conn, d)
        yield pg_cluster.url(name), data
    finally:
        with psycopg.connect(pg_cluster.url(), autocommit=True) as admin:
            admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


@pytest.mark.postgres
@pytest.mark.fixtures_required
def test_buscar_a_known_phrase_of_respuestas_gives_page_44(books, tmp_path):
    url, data = books
    text = next(p for p in data["respuestas"]["pages"] if p["pdf_page"] == 40)["clean"]["text"]
    words = [w.strip("\"“”«»") for w in text.split()]
    words = [w for w in words if w and not w.startswith("-")]
    phrase = "«" + " ".join(words[len(words) // 2 : len(words) // 2 + 6]) + "»"

    result = _run(["buscar", phrase, "--doc", "DOC-901", "--limite", "3"], tmp_path, url)
    assert result.returncode == 0, result.stderr
    first = next(line for line in result.stdout.splitlines() if line.strip().startswith("1."))
    assert "· p. 44 · coincidencia exacta" in first, result.stdout


@pytest.mark.postgres
@pytest.mark.fixtures_required
def test_verificar_finds_the_damaged_title_of_el_oficio(books, tmp_path):
    url, _ = books
    result = _run(["verificar", "Some Functions of Qualitative Analysis in Social Research"], tmp_path, url)
    assert result.returncode == 0, result.stderr
    assert "nunliiative" in result.stdout
    assert "DOC-902 · p. 59 ·" in result.stdout
