"""Búsqueda por palabras completa (tarea 3 del Paso 3, CLAUDE.md §14).

Orden por es_rank con desempate por la palabra escrita, filtro por documento, página exacta de
la coincidencia, confianza de la página, resaltado y fragmentos repetidos por el solapamiento.
Las frases de los libros se toman del JSON al ejecutar: el repositorio no guarda su texto.
"""

import re
import uuid
from pathlib import Path

import psycopg
import pytest

from api.db.load_json import load_document, read_document
from api.db.migrate import apply_migrations
from api.search.compile import QueryError
from api.search.engine import search

pytestmark = pytest.mark.postgres

MIGRATIONS_DIR = Path(__file__).resolve().parents[3] / "db" / "migrations"


def _doc(make_document, doc_id, sha_char, pages, chunks=None, printed=None):
    """Documento sintético: ``pages`` = textos limpios; ``chunks`` = (texto, [(pdf, a, b)], solape).

    Sin ``chunks``, un fragmento por página con su texto completo. ``printed`` = por página
    (página impresa, confianza, por verificar, leído).
    """
    data = make_document(sha256=sha_char * 64, doc_id=doc_id, n_pages=len(pages))
    for i, text in enumerate(pages):
        page = data["pages"][i]
        page["clean"]["text"] = text
        page["lines"][1]["text"] = text
        if printed:
            number, conf, review, raw = printed[i]
            page["printed"].update(
                page=number, value=int(number) if number and number.isdigit() else None,
                style="arabic" if number else None, confidence=conf, needs_review=review, raw=raw,
            )  # fmt: skip
    if chunks is None:
        chunks = [(text, [(i + 1, 0, len(text))], 0) for i, text in enumerate(pages)]
    data["chunks"] = []
    for i, (text, spans, overlap) in enumerate(chunks, start=1):
        first, last = data["pages"][spans[0][0] - 1], data["pages"][spans[-1][0] - 1]
        data["chunks"].append({
            "chunk_id": f"{doc_id}-{i:05d}", "index": i, "text": text, "overlap_prev": overlap,
            "pdf_page_start": spans[0][0], "pdf_page_end": spans[-1][0],
            "printed_page_start": first["printed"]["page"], "printed_page_end": last["printed"]["page"],
            "printed_confidence_start": first["printed"]["confidence"],
            "printed_confidence_end": last["printed"]["confidence"],
            "page_spans": [{"pdf_page": p, "char_start": a, "char_end": b, "line_start": 1, "line_end": 1}
                           for p, a, b in spans],
        })  # fmt: skip
    return data


@pytest.fixture
def db(migrated_db):
    with psycopg.connect(migrated_db) as conn:
        yield conn


def _load(conn, data):
    load_document(conn, data)
    conn.commit()


def _texts(result):
    return [hit.text for hit in result.hits]


def test_results_are_ranked_and_counted(db, make_document):
    _load(db, _doc(make_document, "DOC-100", "a", [
        "El campo escolar y la escuela rural del país.",
        "El campo, el campo y el campo escolar.",
        "Nada que ver con la búsqueda.",
    ]))  # fmt: skip
    result = search(db, "campo")
    assert _texts(result) == ["El campo, el campo y el campo escolar.", "El campo escolar y la escuela rural del país."]
    assert result.total == 2
    assert result.hits[0].score > result.hits[1].score


def test_limit_keeps_the_total(db, make_document):
    _load(db, _doc(make_document, "DOC-100", "a", [f"El campo número {i}." for i in range(1, 6)]))
    result = search(db, "campo", limit=2)
    assert len(result.hits) == 2
    assert result.total == 5


def test_ties_put_the_word_as_written_first(db, make_document):
    # Misma puntuación: una aparición y el mismo número de palabras con contenido.
    # "educativa" encuentra "educación" por familia; no se excluye: solo va después.
    _load(db, _doc(make_document, "DOC-100", "a", [
        "La reforma educación del país.",
        "La reforma educativa del país.",
    ]))  # fmt: skip
    result = search(db, "educativa")
    assert _texts(result) == ["La reforma educativa del país.", "La reforma educación del país."]
    assert result.hits[0].score == pytest.approx(result.hits[1].score)
    assert (result.hits[0].exact_words, result.hits[1].exact_words) == (1, 0)


def test_tie_break_ignores_case_and_accents(db, make_document):
    _load(db, _doc(make_document, "DOC-100", "a", [
        "La EDUCACIÓN del país.",
        "La educativa del país.",
    ]))  # fmt: skip
    result = search(db, "educacion")  # sin tilde, como lo escribiría el investigador
    assert result.hits[0].text == "La EDUCACIÓN del país."


def test_tie_break_never_beats_a_higher_score(db, make_document):
    _load(db, _doc(make_document, "DOC-100", "a", [
        "La educativa del país.",
        "La educación y la educación del país.",
    ]))  # fmt: skip
    result = search(db, "educativa")
    assert result.hits[0].text == "La educación y la educación del país."  # dos apariciones


def test_filter_by_document(db, make_document):
    _load(db, _doc(make_document, "DOC-100", "a", ["El campo escolar."]))
    _load(db, _doc(make_document, "DOC-101", "b", ["Otro campo escolar."]))
    assert {h.doc_id for h in search(db, "campo").hits} == {"DOC-100", "DOC-101"}
    assert {h.doc_id for h in search(db, "campo", doc_ids=["DOC-101"]).hits} == {"DOC-101"}


def test_phrases_and_exclusions_go_through(db, make_document):
    _load(db, _doc(make_document, "DOC-100", "a", [
        "El capital cultural de la familia.",
        "El capital y lo cultural de la escuela.",
        "El capital cultural de la escuela.",
    ]))  # fmt: skip
    assert _texts(search(db, '"capital cultural" -escuela')) == ["El capital cultural de la familia."]


def test_query_errors_are_raised(db):
    with pytest.raises(QueryError):
        search(db, "de la")


def test_no_results(db, make_document):
    _load(db, _doc(make_document, "DOC-100", "a", ["El campo escolar."]))
    result = search(db, "economía")
    assert result.hits == () and result.total == 0


def test_highlights_mark_every_form_of_the_query_words(db, make_document):
    text = "Las evaluaciones y la evaluación del CAMPO; el campo escolar."
    _load(db, _doc(make_document, "DOC-100", "a", [text]))
    hit = search(db, "evaluación campo").hits[0]
    assert [text[a:b] for a, b in hit.highlights] == ["evaluaciones", "evaluación", "CAMPO", "campo"]


def test_exact_page_inside_a_chunk_that_crosses_pages(db, make_document):
    page1 = "Primera página.\nHabla del capital cultural."
    page2 = "Segunda página.\nHabla del campo escolar."
    chunk = "Primera página. Habla del capital cultural.\n\nSegunda página. Habla del campo escolar."
    _load(db, _doc(make_document, "DOC-100", "a", [page1, page2],
                   chunks=[(chunk, [(1, 0, len(page1)), (2, 0, len(page2))], 0)]))  # fmt: skip
    hit = search(db, "campo").hits[0]
    assert [p.pdf_page for p in hit.pages] == [1, 2]
    assert [p.pdf_page for p in hit.match_pages] == [2]
    assert hit.page_label == "p. 12"
    both = search(db, "capital campo").hits[0]
    assert [p.pdf_page for p in both.match_pages] == [1, 2]
    assert both.page_label == "pp. 11–12"


def test_doubtful_pages_are_never_shown_as_sure(db, make_document):
    pages = ["El campo uno.", "El campo dos.", "El campo tres.", "El campo cuatro."]
    printed = [
        ("44", "high", False, "44"),
        ("45", "inferred", False, "4 5"),
        (None, "none", True, None),
        ("47", "high", True, "47"),
    ]
    _load(db, _doc(make_document, "DOC-100", "a", pages, printed=printed))
    labels = {h.text: h.page_label for h in search(db, "campo").hits}
    assert labels == {
        "El campo uno.": "p. 44",
        "El campo dos.": "p. 45 (inferida; se leyó «4 5»)",
        "El campo tres.": "sin página impresa (PDF 3) · por verificar",
        "El campo cuatro.": "p. 47 · por verificar",
    }


def test_overlap_duplicates_keep_the_best(db, make_document):
    page = "Texto inicial sin nada. La frase compartida sobre el campo. Texto final distinto."
    first = "Texto inicial sin nada. La frase compartida sobre el campo."
    second = "La frase compartida sobre el campo. Texto final distinto."
    overlap = len("La frase compartida sobre el campo.")
    start2 = page.index(second)
    _load(db, _doc(make_document, "DOC-100", "a", [page], chunks=[
        (first, [(1, 0, len(first))], 0),
        (second, [(1, start2, len(page))], overlap),
    ]))  # fmt: skip
    result = search(db, "campo")
    assert len(result.hits) == 1
    # Si el segundo también coincide fuera del tramo compartido, se muestran los dos.
    assert len(search(db, "campo texto").hits) == 2


# --- Con los libros reales (criterios de aceptación 1 y 5) ------------------------------------


@pytest.fixture(scope="module")
def respuestas(pg_cluster, book_json):
    data = read_document(book_json("respuestas"))
    name = f"t_search_{uuid.uuid4().hex[:8]}"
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


def _phrase_from(text: str, words: int = 6) -> str:
    tokens = [re.sub(r"[\"“”«»]", "", t) for t in text.split()]
    tokens = [t for t in tokens if t and not t.startswith("-")]
    mid = len(tokens) // 2
    return '"' + " ".join(tokens[mid : mid + words]) + '"'


@pytest.mark.fixtures_required
def test_known_phrase_returns_its_chunk_with_the_printed_page(respuestas):
    """Criterio 1: PDF 40 de Respuestas → página impresa 44, alta."""
    url, data = respuestas
    page40 = next(p for p in data["pages"] if p["pdf_page"] == 40)
    assert (page40["printed"]["page"], page40["printed"]["confidence"]) == ("44", "high")
    phrase = _phrase_from(page40["clean"]["text"])
    with psycopg.connect(url) as conn:
        result = search(conn, phrase)
    assert result.hits, phrase
    top = result.hits[0]
    assert [(p.pdf_page, p.printed_page, p.confidence) for p in top.match_pages] == [(40, "44", "high")]
    assert top.page_label == "p. 44"


@pytest.mark.fixtures_required
def test_match_in_a_cross_page_chunk_gets_the_exact_page(respuestas):
    """Criterio 5: en un fragmento que cruza de página, la coincidencia da su página."""
    url, data = respuestas
    chunk = next(c for c in data["chunks"] if c["pdf_page_start"] == 40 and c["pdf_page_end"] == 41)
    span41 = next(s for s in chunk["page_spans"] if s["pdf_page"] == 41)
    page41 = next(p for p in data["pages"] if p["pdf_page"] == 41)
    phrase = _phrase_from(page41["clean"]["text"][span41["char_start"] : span41["char_end"]], words=5)
    with psycopg.connect(url) as conn:
        result = search(conn, phrase)
    hit = next((h for h in result.hits if h.chunk_index == chunk["index"]), None)
    candidates = [h for h in result.hits if h.chunk_index in (chunk["index"], chunk["index"] + 1)]
    assert candidates, phrase  # el fragmento o, si era repetido por el solape, el siguiente
    for h in candidates:
        assert [(p.pdf_page, p.printed_page) for p in h.match_pages] == [(41, page41["printed"]["page"])]
    if hit is not None:
        assert [p.pdf_page for p in hit.pages] == [40, 41]


@pytest.mark.fixtures_required
def test_every_chunk_of_the_book_maps_to_its_pages(respuestas):
    """La correspondencia texto del fragmento ↔ páginas vale en todos los fragmentos cargados."""
    url, _ = respuestas
    with psycopg.connect(url) as conn:
        result = search(conn, "campo", limit=1000)
    assert result.hits
    for hit in result.hits:
        assert hit.match_pages, hit.ref
