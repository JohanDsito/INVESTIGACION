"""Verificador de citas contra la base (tarea 6 del Paso 3, CLAUDE.md §14, decisión 7).

Documentos sintéticos; la prueba con los libros y la calibración están en
``test_verify_books_db.py``.
"""

import psycopg
import pytest

from api.db.load_json import load_document
from api.search.verify import MATCH, NOT_FOUND, PARTIAL, verify

pytestmark = pytest.mark.postgres

P1 = ("La reforma educativa de 1994 reorganizó el sistema escolar colombiano y fijó nuevos fines "
      "para la escuela pública. Los maestros recibieron la noticia con desconfianza.")  # fmt: skip
P2 = ("La evaluación de la calidad se convirtió desde entonces en una obsesión administrativa, "
      "medida con pruebas estandarizadas que pocas veces consultaron a los docentes.")  # fmt: skip
P3 = ("Los inspectores escolares visitaban las escuelas rurales dos veces al año y redactaban "
      "informes sobre la asistencia, la higiene y la disciplina de los alumnos.")  # fmt: skip
OCR = ("Los inspectorcs escoiares visitaban las cscuelas rurales dos vcces al año y redactaban "
       "infomies sobre la asistencia, la higiene y la disciplina de los alurnnos.")  # fmt: skip


def _doc(make_document, doc_id, sha_char, pages, printed=None):
    """Un fragmento por página y uno que cruza de la 1 a la 2 (últimas/primeras 60 letras)."""
    data = make_document(sha256=sha_char * 64, doc_id=doc_id, n_pages=len(pages))
    chunks = []
    for i, text in enumerate(pages):
        page = data["pages"][i]
        page["clean"]["text"] = text
        if printed and printed[i] is None:
            page["printed"] = {"page": None, "value": None, "style": None, "confidence": "none",
                               "needs_review": True, "raw": None, "source_line": None}  # fmt: skip
        chunks.append((i + 1, i + 1, text, [(i + 1, 0, len(text))]))
    if len(pages) >= 2:
        a, b = pages[0], pages[1]
        chunks.append((1, 2, a[-60:] + " " + b[:60], [(1, len(a) - 60, len(a)), (2, 0, 60)]))
    data["chunks"] = []
    for n, (start, end, text, spans) in enumerate(chunks, start=1):
        p_start, p_end = data["pages"][start - 1]["printed"], data["pages"][end - 1]["printed"]
        data["chunks"].append({
            "chunk_id": f"{doc_id}-{n:05d}", "index": n, "text": text, "overlap_prev": 0,
            "pdf_page_start": start, "pdf_page_end": end,
            "printed_page_start": p_start["page"], "printed_page_end": p_end["page"],
            "printed_confidence_start": p_start["confidence"], "printed_confidence_end": p_end["confidence"],
            "page_spans": [{"pdf_page": p, "char_start": s, "char_end": e, "line_start": 1, "line_end": 1}
                           for p, s, e in spans],
        })  # fmt: skip
    return data


@pytest.fixture
def db(migrated_db, make_document):
    with psycopg.connect(migrated_db) as conn:
        load_document(conn, _doc(make_document, "DOC-100", "a", [P1, P2]))
        load_document(conn, _doc(make_document, "DOC-101", "b", [OCR, "Página sin interés para la cita."]))
        conn.commit()
        yield conn


def test_an_exact_quote_matches_with_its_page(db):
    result = verify(db, "fijó nuevos fines para la escuela pública")
    assert result.verdict == MATCH
    assert result.similarity == pytest.approx(100)
    (match,) = result.matches
    assert (match.doc_id, match.page_label) == ("DOC-100", "p. 11")
    assert match.passage == "fijó nuevos fines para la escuela pública"


def test_case_accents_and_punctuation_do_not_matter(db):
    result = verify(db, "«Fijo nuevos fines, para la ESCUELA publica»")
    assert result.verdict == MATCH
    assert result.matches[0].passage == "fijó nuevos fines para la escuela pública"


def test_a_quote_that_crosses_pages_gives_both(db):
    quote = "Los maestros recibieron la noticia con desconfianza. La evaluación de la calidad se convirtió"
    result = verify(db, quote)
    assert result.verdict == MATCH
    assert result.matches[0].page_label == "pp. 11–12"


def test_a_well_written_quote_finds_the_ocr_damaged_passage(db):
    result = verify(db, "Los inspectores escolares visitaban las escuelas rurales dos veces al año")
    assert result.verdict in (MATCH, PARTIAL)
    assert result.matches[0].doc_id == "DOC-101"
    assert result.matches[0].passage.startswith("Los inspectorcs escoiares")


def test_a_quote_with_changed_words_is_partial(db):
    result = verify(db, "La reforma educativa de 1994 reorganizó el sistema universitario colombiano y fijó otros fines")
    assert result.verdict == PARTIAL
    assert 75 <= result.similarity < 95


def test_an_invented_quote_is_not_found(db):
    result = verify(db, "El Ministerio garantizó desde 1950 la gratuidad total de la secundaria en todo el país")
    assert result.verdict == NOT_FOUND
    assert result.matches == ()
    assert result.similarity < 75


def test_the_closest_passage_is_given_as_a_hint_only(db):
    result = verify(db, "La evaluación de la calidad se convirtió en una costumbre del gobierno nacional sin pruebas")
    if result.verdict == NOT_FOUND:
        assert result.matches == ()
        assert result.closest is not None and result.closest.similarity < 75


def test_filter_by_document(db):
    assert verify(db, "fijó nuevos fines para la escuela pública", doc_ids=["DOC-101"]).verdict == NOT_FOUND


def test_a_doubtful_page_is_never_shown_as_sure(migrated_db, make_document):
    with psycopg.connect(migrated_db) as conn:
        load_document(conn, _doc(make_document, "DOC-102", "c", [P3, P1], printed=[None, "x"]))
        result = verify(conn, "redactaban informes sobre la asistencia, la higiene y la disciplina")
    assert result.verdict == MATCH
    assert result.matches[0].page_label == "sin página impresa (PDF 1) · por verificar"


def test_long_quotes_are_verified_in_pieces(db):
    result = verify(db, P1 + " " + P2, piece_chars=200)
    assert result.pieces == 2
    assert result.verdict == MATCH
    assert result.matches[0].page_label == "pp. 11–12"


def test_a_long_quote_with_an_invented_half_is_not_a_match(db):
    invented = ("Sin embargo, el gobierno departamental decidió suspender la reforma en 1996 por falta de "
                "presupuesto, y la mayor parte de las escuelas volvió a sus antiguos planes de estudio.")  # fmt: skip
    result = verify(db, P1 + " " + invented, piece_chars=200)
    assert result.pieces == 2
    assert result.verdict != MATCH


def test_quotes_repeated_in_two_places_return_both(migrated_db, make_document):
    with psycopg.connect(migrated_db) as conn:
        load_document(conn, _doc(make_document, "DOC-103", "d", [P1, P3]))
        load_document(conn, _doc(make_document, "DOC-104", "e", [P2, P1]))
        result = verify(conn, "fijó nuevos fines para la escuela pública")
    assert sorted((m.doc_id, m.page_label) for m in result.matches) == [("DOC-103", "p. 11"), ("DOC-104", "p. 12")]


def test_synonyms_are_never_used(db):
    gid = db.execute("INSERT INTO synonym_groups (label) VALUES ('escuela') RETURNING id").fetchone()[0]
    for term in ("escuela pública", "colegio oficial"):
        db.execute("INSERT INTO synonym_terms (group_id, term) VALUES (%s, %s)", (gid, term))
    result = verify(db, "fijó nuevos fines para el colegio oficial")
    assert result.similarity < 95


def test_empty_quotes_are_rejected(db):
    with pytest.raises(ValueError):
        verify(db, "  «» ... ")
