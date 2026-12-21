"""Carga de los dos libros de prueba (fixtures/) y comparación completa con su JSON.

Las frases de búsqueda se toman del propio JSON al ejecutar: el repositorio no guarda texto
de los libros (derechos de autor).
"""

import json
import re
import uuid
from pathlib import Path

import psycopg
import pytest

from api.db.load_json import load_document, read_document
from api.db.migrate import apply_migrations

pytestmark = [pytest.mark.postgres, pytest.mark.fixtures_required]

MIGRATIONS_DIR = Path(__file__).resolve().parents[3] / "db" / "migrations"


@pytest.fixture(scope="module")
def books(pg_cluster, book_json):
    paths = {name: book_json(name) for name in ("respuestas", "oficio")}
    data = {name: read_document(path) for name, path in paths.items()}
    name = f"t_books_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(pg_cluster.url(), autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{name}" TEMPLATE template0 ENCODING \'UTF8\'')
    url = pg_cluster.url(name)
    try:
        with psycopg.connect(url) as conn:
            apply_migrations(conn, MIGRATIONS_DIR)
        results = {}
        for key, doc in data.items():
            with psycopg.connect(url) as conn:
                results[key] = load_document(conn, doc)
        yield url, data, results
    finally:
        with psycopg.connect(pg_cluster.url(), autocommit=True) as admin:
            admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


def test_counts_match_the_json(books):
    url, data, results = books
    assert results["respuestas"].pages == 176
    assert results["oficio"].pages == 373
    with psycopg.connect(url) as conn:
        for key, doc in data.items():
            doc_id = doc["document"]["doc_id"]
            pages, chunks = conn.execute(
                "SELECT (SELECT count(*) FROM pages p WHERE p.document_id = d.id), "
                "(SELECT count(*) FROM chunks c WHERE c.document_id = d.id) "
                "FROM documents d WHERE d.doc_id = %s",
                (doc_id,),
            ).fetchone()
            assert (pages, chunks) == (len(doc["pages"]), len(doc["chunks"]))


def test_every_page_matches_the_json(books):
    url, data, _ = books
    with psycopg.connect(url) as conn:
        for doc in data.values():
            rows = conn.execute(
                "SELECT p.pdf_page, p.printed_page, p.printed_value, p.printed_style, "
                "p.printed_confidence, p.printed_needs_review, p.printed_raw, p.text_source, "
                "p.text_layer_status, p.clean_text "
                "FROM pages p JOIN documents d ON d.id = p.document_id "
                "WHERE d.doc_id = %s ORDER BY p.pdf_page",
                (doc["document"]["doc_id"],),
            ).fetchall()
            expected = [
                (
                    page["pdf_page"], page["printed"]["page"], page["printed"]["value"],
                    page["printed"]["style"], page["printed"]["confidence"],
                    page["printed"]["needs_review"], page["printed"]["raw"], page["text_source"],
                    page["text_layer"]["status"], page["clean"]["text"],
                )
                for page in doc["pages"]
            ]  # fmt: skip
            assert rows == expected


def test_every_chunk_matches_the_json(books):
    url, data, _ = books
    with psycopg.connect(url) as conn:
        for doc in data.values():
            rows = conn.execute(
                "SELECT c.chunk_index, c.text, c.overlap_prev, c.pdf_page_start, c.pdf_page_end, "
                "c.printed_page_start, c.printed_page_end, c.printed_confidence_start, "
                "c.printed_confidence_end, c.page_spans "
                "FROM chunks c JOIN documents d ON d.id = c.document_id "
                "WHERE d.doc_id = %s ORDER BY c.chunk_index",
                (doc["document"]["doc_id"],),
            ).fetchall()
            expected = [
                (
                    c["index"], c["text"], c["overlap_prev"], c["pdf_page_start"], c["pdf_page_end"],
                    c["printed_page_start"], c["printed_page_end"], c["printed_confidence_start"],
                    c["printed_confidence_end"], c["page_spans"],
                )
                for c in doc["chunks"]
            ]  # fmt: skip
            assert rows == expected


def test_document_metadata_matches_the_json(books):
    url, data, _ = books
    doc = data["respuestas"]
    with psycopg.connect(url) as conn:
        row = conn.execute(
            "SELECT source_file, sha256, page_count, printed_page_summary, processing_config, "
            "manual_rules FROM documents WHERE doc_id = %s",
            (doc["document"]["doc_id"],),
        ).fetchone()
    assert row == (
        doc["document"]["source_file"], doc["document"]["sha256"], doc["document"]["page_count"],
        doc["document"]["printed_page_summary"], doc["config"], doc["manual_rules"],
    )  # fmt: skip


def test_respuestas_pdf_40_is_printed_44_high(books):
    url, data, _ = books
    with psycopg.connect(url) as conn:
        row = conn.execute(
            "SELECT p.printed_page, p.printed_confidence FROM pages p "
            "JOIN documents d ON d.id = p.document_id WHERE d.doc_id = %s AND p.pdf_page = 40",
            (data["respuestas"]["document"]["doc_id"],),
        ).fetchone()
    assert row == ("44", "high")


def _content_words(text: str, start: int, count: int) -> list[str]:
    words = [w for w in re.findall(r"[^\W\d_]{5,}", text)]
    return words[start : start + count]


def test_full_text_search_finds_a_passage_of_page_40_with_its_printed_page(books):
    """Criterio de la Fase 1, versión básica: unas palabras de la PDF 40 dan su página 44."""
    url, data, _ = books
    doc = data["respuestas"]
    target = next(c for c in doc["chunks"] if c["pdf_page_start"] == c["pdf_page_end"] == 40)
    words = _content_words(target["text"], 5, 5)
    with psycopg.connect(url) as conn:
        found = conn.execute(
            "SELECT c.chunk_index, c.printed_page_start FROM chunks c "
            "JOIN documents d ON d.id = c.document_id "
            "WHERE d.doc_id = %s AND es_tsvector(c.text) @@ es_tsquery(%s)",
            (doc["document"]["doc_id"], " ".join(words)),
        ).fetchall()
    assert (target["index"], "44") in found, (words, found)


def test_trigram_search_finds_a_passage_with_ocr_like_errors(books):
    """Una frase de El oficio con errores tipo OCR se encuentra por trigramas en su fragmento."""
    url, data, _ = books
    doc = data["oficio"]
    target = doc["chunks"][len(doc["chunks"]) // 2]
    phrase = " ".join(target["text"].split()[10:18])  # 8 palabras seguidas, como una cita
    # Tres errores típicos de OCR: i→l, e→c, m→rn (cada uno una sola vez).
    damaged = phrase.replace("i", "l", 1).replace("e", "c", 1).replace("m", "rn", 1)
    assert damaged != phrase
    with psycopg.connect(url) as conn:
        conn.execute("SET pg_trgm.word_similarity_threshold = 0.5")
        found = conn.execute(
            "SELECT c.chunk_index FROM chunks c JOIN documents d ON d.id = c.document_id "
            "WHERE d.doc_id = %(doc)s "
            "AND f_unaccent(lower(%(q)s)) OPERATOR(extensions.<%%) f_unaccent(lower(c.text)) "
            "ORDER BY extensions.word_similarity(f_unaccent(lower(%(q)s)), f_unaccent(lower(c.text))) DESC "
            "LIMIT 3",
            {"doc": doc["document"]["doc_id"], "q": damaged},
        ).fetchall()
    assert target["index"] in [row[0] for row in found], (damaged, found)


def test_database_payload_excludes_lines_and_ocr_words(books):
    """Las líneas y las cajas de palabras del OCR van al JSON de R2, no a la base."""
    url, _, _ = books
    with psycopg.connect(url) as conn:
        columns = {
            row[0]
            for row in conn.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name = 'pages'"
            )
        }
    assert not columns & {"lines", "ocr", "words"}


def test_loaded_json_can_be_reloaded_with_replace(books, pg_cluster):
    url, data, results = books
    with psycopg.connect(url) as conn:
        again = load_document(conn, json.loads(json.dumps(data["oficio"])), replace=True)
    assert again.replaced and again.document_id == results["oficio"].document_id
    assert again.chunks == len(data["oficio"]["chunks"])
