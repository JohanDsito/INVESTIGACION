"""Orden estable de la búsqueda (Paso 4, tarea 4; decisión del 26 dic. 2026, CLAUDE.md §16).

La interfaz muestra "más resultados" repitiendo la búsqueda con un límite mayor (20, 40… 200)
y agrega los nuevos debajo. Para que eso no mueva ni cambie los anteriores, el orden tiene que
ser total y no depender del límite: a igual relevancia (o sin ordenar, o con igual parecido)
decide un desempate fijo, por documento (DOC-200 antes que DOC-1000) y posición del fragmento.

Los documentos se cargan al revés del orden de la biblioteca (DOC-1000 primero), para que el
orden físico de la tabla no esconda un ``LIMIT`` sin ``ORDER BY``. Textos inventados.
"""

import psycopg
import pytest

from api.search.engine import search

pytestmark = pytest.mark.postgres

TEXT = "El campo científico y el campo escolar se disputan la autoridad."
N_CHUNKS = 60


def _doc(make_document, doc_id: str, sha_char: str, n: int) -> dict:
    data = make_document(sha256=sha_char * 64, doc_id=doc_id, n_pages=n)
    data["chunks"] = []
    for i in range(n):
        data["pages"][i]["clean"]["text"] = TEXT
        data["chunks"].append({
            "chunk_id": f"{doc_id}-{i + 1:05d}", "index": i + 1, "text": TEXT, "overlap_prev": 0,
            "pdf_page_start": i + 1, "pdf_page_end": i + 1,
            "printed_page_start": str(i + 11), "printed_page_end": str(i + 11),
            "printed_confidence_start": "high", "printed_confidence_end": "high",
            "page_spans": [{"pdf_page": i + 1, "char_start": 0, "char_end": len(TEXT),
                            "line_start": 1, "line_end": 1}],
        })  # fmt: skip
    return data


@pytest.fixture
def db(migrated_db, make_document):
    from api.db.load_json import load_document

    with psycopg.connect(migrated_db) as conn:
        load_document(conn, _doc(make_document, "DOC-1000", "b", N_CHUNKS))  # primero en la tabla
        load_document(conn, _doc(make_document, "DOC-200", "a", N_CHUNKS))
        conn.commit()
        yield conn


def _refs(result) -> list[tuple[str, int]]:
    return [(h.doc_id, h.chunk_index) for h in result.hits]


def _library_order(refs):
    return sorted(refs, key=lambda r: (len(r[0]), r[0], r[1]))


def _alternating(refs):
    """Orden de la vía sin ordenar (Paso 4, tarea 7): el primero de cada documento, luego el
    segundo… Aquí todos los fragmentos son candidatos, así que el puesto es su posición."""
    return sorted(refs, key=lambda r: (r[1], len(r[0]), r[0]))


CASES = {
    "ordenada (empates)": dict(text="campo", rank_limit=None, approximate=False),
    "sin ordenar por relevancia": dict(text="campo", rank_limit=5, approximate=False),
    "aproximada (empates)": dict(text="campx cientifico", rank_limit=None, threshold=0.3),
}


@pytest.mark.parametrize("case", list(CASES))
def test_asking_for_more_keeps_the_first_results_and_their_order(db, case):
    options = dict(CASES[case])
    text = options.pop("text")
    first = search(db, text, synonyms=False, limit=20, **options)
    more = search(db, text, synonyms=False, limit=40, **options)
    assert len(first.hits) == 20 and len(more.hits) == 40
    assert _refs(more)[:20] == _refs(first)


@pytest.mark.parametrize("case", list(CASES))
def test_ties_follow_the_library_order(db, case):
    options = dict(CASES[case])
    text = options.pop("text")
    result = search(db, text, synonyms=False, limit=40, **options)
    refs = _refs(result)
    expected = _alternating if case == "sin ordenar por relevancia" else _library_order
    assert refs == expected(refs)
    assert refs[0] == ("DOC-200", 1)  # DOC-200 antes que DOC-1000, aunque se cargó después


def test_the_cases_take_the_path_they_claim(db):
    """Guardia de la prueba: cada caso recorre de verdad la vía que dice."""
    ranked = search(db, "campo", synonyms=False, limit=20, rank_limit=None, approximate=False)
    assert ranked.ranked is True and all(h.score is not None for h in ranked.hits)
    unranked = search(db, "campo", synonyms=False, limit=20, rank_limit=5, approximate=False)
    assert unranked.ranked is False
    approx = search(db, "campx cientifico", synonyms=False, limit=20, rank_limit=None, threshold=0.3)
    assert approx.total == 0 and len(approx.hits) == 20
    assert all(h.similarity is not None for h in approx.hits)


def test_two_hundred_results_extend_forty(db):
    forty = search(db, "campo", synonyms=False, limit=40, rank_limit=5, approximate=False)
    many = search(db, "campo", synonyms=False, limit=200, rank_limit=5, approximate=False)
    assert len(many.hits) == 2 * N_CHUNKS  # todos los que hay
    assert _refs(many)[:40] == _refs(forty)


# --- Sin ordenar, con frases: se comprueban por tandas, en el orden alterno --------------------

OTHER = "El científico mira el campo desde lejos."  # las dos palabras, pero no la frase


def _mixed(make_document, doc_id: str, sha_char: str, n: int) -> dict:
    data = _doc(make_document, doc_id, sha_char, n)
    for i, chunk in enumerate(data["chunks"]):
        if i % 2:  # posiciones pares (2, 4…): sin la frase
            chunk["text"] = OTHER
            data["pages"][i]["clean"]["text"] = OTHER
            chunk["page_spans"][0]["char_end"] = len(OTHER)
    return data


@pytest.fixture
def mixed_db(migrated_db, make_document):
    from api.db.load_json import load_document

    with psycopg.connect(migrated_db) as conn:
        load_document(conn, _mixed(make_document, "DOC-1000", "d", N_CHUNKS))
        load_document(conn, _mixed(make_document, "DOC-200", "c", N_CHUNKS))
        conn.commit()
        yield conn


def test_unranked_phrases_are_checked_in_batches_alternating_documents(mixed_db, monkeypatch):
    from api.search import engine

    monkeypatch.setattr(engine, "UNRANKED_BATCH", 7)  # varias tandas, de tamaño impar
    first = search(mixed_db, '"campo científico"', synonyms=False, limit=20, rank_limit=5, approximate=False)
    more = search(mixed_db, '"campo científico"', synonyms=False, limit=40, rank_limit=5, approximate=False)
    assert first.ranked is False
    refs = _refs(more)
    assert refs[:20] == _refs(first)
    assert refs == _alternating(refs)
    assert all(index % 2 == 1 for _, index in refs)  # solo los que tienen la frase
    assert refs == [ref for i in range(1, 40, 2) for ref in (("DOC-200", i), ("DOC-1000", i))]
