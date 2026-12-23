"""Búsqueda aproximada por trigramas (tarea 4 del Paso 3, CLAUDE.md §14).

Decisión del 23 dic. 2026: primero todas las coincidencias por palabras, en su orden; después
las que solo salen por trigramas (p. ej., pasajes con OCR dañado), por parecido y marcadas
"aproximada". No se fusionan con RRF: los trigramas premian el texto literal y sacaban del
top 20 las coincidencias por familia ("sociólogo": de 6 a 0), contra la decisión de que la
palabra escrita solo desempata. RRF queda para la búsqueda semántica.
"""

import re
import uuid
from pathlib import Path

import psycopg
import pytest

from api.db.load_json import load_document, read_document
from api.db.migrate import apply_migrations
from api.search.engine import search

pytestmark = pytest.mark.postgres

MIGRATIONS_DIR = Path(__file__).resolve().parents[3] / "db" / "migrations"


def _doc(make_document, doc_id, sha_char, texts):
    """Un fragmento por página, con el texto completo de la página."""
    data = make_document(sha256=sha_char * 64, doc_id=doc_id, n_pages=len(texts))
    data["chunks"] = []
    for i, text in enumerate(texts):
        data["pages"][i]["clean"]["text"] = text
        data["chunks"].append({
            "chunk_id": f"{doc_id}-{i + 1:05d}", "index": i + 1, "text": text, "overlap_prev": 0,
            "pdf_page_start": i + 1, "pdf_page_end": i + 1,
            "printed_page_start": str(i + 11), "printed_page_end": str(i + 11),
            "printed_confidence_start": "high", "printed_confidence_end": "high",
            "page_spans": [{"pdf_page": i + 1, "char_start": 0, "char_end": len(text),
                            "line_start": 1, "line_end": 1}],
        })  # fmt: skip
    return data


@pytest.fixture
def db(migrated_db, make_document):
    with psycopg.connect(migrated_db) as conn:
        load_document(conn, _doc(make_document, "DOC-100", "a", [
            # Exacta (las dos palabras), pero lejos una de otra: se parece menos que la aproximada.
            "El capital de la familia obrera no es solo económico: también es cultural.",
            "Hablaba del capital cultral de la escuela.",       # error de OCR: aproximada
            "Nada que ver con la búsqueda.",
        ]))  # fmt: skip
        load_document(conn, _doc(make_document, "DOC-101", "b", [
            "Otro capital cultral heredado.",
            "Lo saben quienes, en el campocientífico, buscan prestigio.",  # palabras pegadas (OCR)
        ]))  # fmt: skip
        conn.commit()
        yield conn


def _summary(result):
    return [(h.doc_id, h.chunk_index, h.source) for h in result.hits]


def test_exact_matches_come_first_then_approximate_ones(db):
    result = search(db, "capital cultural")
    assert _summary(result) == [
        ("DOC-100", 1, "coincidencia exacta"),
        ("DOC-100", 2, "aproximada"),
        ("DOC-101", 1, "aproximada"),
    ]
    assert result.total == 1
    assert result.approximate_total == 2


def test_approximate_hits_carry_similarity_not_rank(db):
    exact, approx, _ = search(db, "capital cultural").hits
    assert exact.score > 0 and exact.similarity is None
    assert approx.score is None and 0.6 <= approx.similarity < 1


def test_exact_first_even_if_an_approximate_one_is_more_similar(db):
    exact, approx, _ = search(db, "capital cultural").hits
    sims = dict(db.execute(
        "SELECT chunk_index, extensions.word_similarity('capital cultural', f_unaccent(lower(text))) FROM chunks "
        "WHERE document_id = (SELECT id FROM documents WHERE doc_id = 'DOC-100')"
    ).fetchall())  # fmt: skip
    assert sims[2] > sims[1]
    assert exact.chunk_index == 1


def test_approximate_search_can_be_turned_off(db):
    result = search(db, "capital cultural", approximate=False)
    assert _summary(result) == [("DOC-100", 1, "coincidencia exacta")]
    assert result.approximate_total is None  # no calculado


def test_no_approximate_search_when_exact_hits_fill_the_limit(db):
    result = search(db, "capital cultural", limit=1)
    assert _summary(result) == [("DOC-100", 1, "coincidencia exacta")]
    assert result.approximate_total is None


def test_exclusions_apply_to_approximate_hits(db):
    assert ("DOC-100", 2, "aproximada") not in _summary(search(db, "capital cultural -escuela"))


def test_document_filter_applies_to_approximate_hits(db):
    assert {h.doc_id for h in search(db, "capital cultural", doc_ids=["DOC-101"]).hits} == {"DOC-101"}


def test_higher_threshold_drops_weak_approximations(db):
    assert search(db, "capital cultural", threshold=0.95).approximate_total == 0


def test_threshold_does_not_leak_into_the_connection(db):
    search(db, "capital cultural", threshold=0.9)
    (value,) = db.execute("SELECT current_setting('pg_trgm.word_similarity_threshold')").fetchone()
    assert float(value) == 0.6


def test_approximate_hits_highlight_similar_words(db):
    hit = next(h for h in search(db, "capital cultural").hits if h.source == "aproximada")
    assert [hit.text[a:b] for a, b in hit.highlights] == ["capital", "cultral"]
    assert hit.page_label == "p. 12"


def test_words_glued_by_ocr_are_found_and_highlighted(db):
    (hit,) = search(db, "campo").hits
    assert (hit.doc_id, hit.chunk_index, hit.source) == ("DOC-101", 2, "aproximada")
    assert [hit.text[a:b] for a, b in hit.highlights] == ["campocientífico"]
    assert [p.printed_page for p in hit.match_pages] == ["12"]


def test_limit_counts_both_groups(db):
    result = search(db, "capital cultural", limit=2)
    assert len(result.hits) == 2
    assert [h.source for h in result.hits] == ["coincidencia exacta", "aproximada"]


# --- El oficio de sociólogo: OCR de ABBYY con errores ----------------------------------------


@pytest.fixture(scope="module")
def oficio(pg_cluster, book_json):
    data = read_document(book_json("oficio"))
    name = f"t_approx_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(pg_cluster.url(), autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{name}" TEMPLATE template0 ENCODING \'UTF8\'')
    url = pg_cluster.url(name)
    try:
        with psycopg.connect(url) as c:
            apply_migrations(c, MIGRATIONS_DIR)
            load_document(c, data)
        yield url, data
    finally:
        with psycopg.connect(pg_cluster.url(), autocommit=True) as admin:
            admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


@pytest.mark.fixtures_required
def test_well_written_words_find_the_ocr_damaged_passage(oficio):
    """La imagen de la PDF 60 dice "Qualitative"; el OCR leyó "nunliiative" (verificado el 23 dic.)."""
    url, data = oficio
    chunk = next(c for c in data["chunks"] if "nunliiative" in c["text"])
    m = re.search(r"(?:\S+ ){3}nunliiative(?: \S+){4}", chunk["text"])
    query = re.sub(r"[\"“”«»]", "", m.group(0)).replace("nunliiative", "Qualitative")
    page = next(p for p in data["pages"] if p["pdf_page"] == chunk["pdf_page_start"])
    with psycopg.connect(url) as conn:
        result = search(conn, query)
    hits = [h for h in result.hits[:10] if "nunliiative" in h.text]
    assert hits, query
    assert hits[0].source == "aproximada"  # "Qualitative" no está: no puede ser exacta
    assert [p.printed_page for p in hits[0].match_pages] == [page["printed"]["page"]]
