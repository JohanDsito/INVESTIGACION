"""Límites de la búsqueda (Paso API, tarea 4; decisiones del 23 dic. 2026, CLAUDE.md §15).

B. Palabras muy comunes: si la consulta coincide (contando los sinónimos) con más fragmentos que
   el umbral ``rank_limit``, no se ordenan por relevancia: se muestran marcados "sin ordenar por
   relevancia", alternando documentos (Paso 4, tarea 7: antes iban por documento y página, y los
   20 primeros salían todos del primer documento), con el recuento por documento y un aviso que
   sugiere la frase exacta entre comillas o elegir un documento.
D. La búsqueda aproximada se corta a los ``approximate_timeout_ms`` (2 s) y lo avisa.
E. Se puede lanzar a propósito sin el corte (``approximate_full``), solo eligiendo documentos.

Vocabulario de la tesis: "calidad", "educación", "educativa" (esta coincide por familia con
"educación"). Los textos son inventados para la prueba.
"""

import psycopg
import pytest
from psycopg import sql

from api.search import engine
from api.search.compile import QueryError
from api.search.engine import rank_notice, search

pytestmark = pytest.mark.postgres

DOC_A = [
    "La calidad de la educación en Colombia depende de los maestros.",  # 1
    "La calidad de la gestión educativa mejoró en las ciudades.",  # 2
    "Los informes sobre calidad señalan brechas regionales.",  # 3
    "La educación rural sigue rezagada frente a la urbana.",  # 4
    "La política educativa de la década fue centralista.",  # 5
    "La eficiencia interna del sistema preocupaba al ministerio.",  # 6: sinónimo (frase)
    "La eficiencia del sistema era interna y externa.",  # 7: las dos palabras, no seguidas
    "Nada de esto en la escuela.",  # 8
]
DOC_B = [
    "La calidad de la escuela rural.",  # 1
    "Un informe del Banco Mundial sobre calidad.",  # 2
]


def _doc(make_document, doc_id, sha_char, texts):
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
    from api.db.load_json import load_document

    with psycopg.connect(migrated_db) as conn:
        load_document(conn, _doc(make_document, "DOC-100", "a", DOC_A))
        load_document(conn, _doc(make_document, "DOC-101", "b", DOC_B))
        (gid,) = conn.execute("INSERT INTO synonym_groups (label) VALUES ('calidad') RETURNING id").fetchone()
        for term in ("calidad", "eficiencia interna"):
            conn.execute("INSERT INTO synonym_terms (group_id, term) VALUES (%s, %s)", (gid, term))
        conn.commit()
        yield conn


def _refs(result):
    return [(h.doc_id, h.chunk_index) for h in result.hits]


# --- B: palabras muy comunes --------------------------------------------------------------------


def test_below_the_limit_results_are_ranked(db):
    result = search(db, "calidad", synonyms=False, rank_limit=5)
    assert result.ranked is True
    assert result.total == 5
    assert all(h.score is not None for h in result.hits)
    assert not any("sin ordenar" in w for w in result.warnings)
    same = search(db, "calidad", synonyms=False, rank_limit=None)
    assert _refs(result) == _refs(same)


def test_calidad_over_the_limit_is_shown_unranked_with_a_useful_message(db):
    result = search(db, "calidad", synonyms=False, rank_limit=3)
    assert result.ranked is False
    assert result.total == 5 and result.total_is_upper_bound is False
    # Alternando documentos: el primero de cada uno, luego el segundo…
    assert _refs(result) == [("DOC-100", 1), ("DOC-101", 1), ("DOC-100", 2), ("DOC-101", 2), ("DOC-100", 3)]
    assert all(h.score is None for h in result.hits)
    (notice,) = [w for w in result.warnings if "sin ordenar por relevancia" in w]
    assert notice.startswith('"calidad" aparece en 5 fragmentos')
    assert "alternando documentos" in notice
    assert "frase exacta entre comillas" in notice
    assert "Banco Mundial" not in notice  # el ejemplo fijo de antes no ayudaba
    assert "elige un documento" in notice
    # Recuento por documento, de más a menos, para elegir uno.
    assert [(c.doc_id, c.count) for c in result.doc_counts] == [("DOC-100", 3), ("DOC-101", 2)]
    assert result.doc_counts[0].source_file == "sintetico.pdf"
    # Las palabras se siguen resaltando.
    assert all(h.text[a:b].lower() == "calidad" for h in result.hits for a, b in h.highlights)


@pytest.mark.parametrize(("word", "count"), [("educación", 4), ("educativa", 4)])
def test_educacion_and_educativa_count_their_family(db, word, count):
    # "educativa" encuentra "educación" (y al revés) por familia: cuentan para el umbral.
    result = search(db, word, rank_limit=3)
    assert result.ranked is False
    assert result.total == count
    (notice,) = [w for w in result.warnings if "sin ordenar por relevancia" in w]
    assert notice.startswith(f'"{word}" aparece en {count} fragmentos')
    assert {h.chunk_index for h in result.hits} == {1, 2, 4, 5}
    assert [(c.doc_id, c.count) for c in result.doc_counts] == [("DOC-100", count)]


def test_several_words_are_suggested_as_the_exact_phrase(db):
    result = search(db, "calidad   educación", synonyms=False, rank_limit=1)
    assert result.ranked is False
    (notice,) = [w for w in result.warnings if "sin ordenar por relevancia" in w]
    assert "como frase exacta, entre comillas: «calidad educación»" in notice


def test_ranked_results_have_no_document_counts(db):
    assert search(db, "calidad", synonyms=False, rank_limit=None).doc_counts == ()


def test_choosing_a_document_gets_the_ranking_back(db):
    result = search(db, "calidad", synonyms=False, doc_ids=["DOC-101"], rank_limit=3)
    assert result.ranked is True and result.total == 2


def test_the_limit_counts_synonyms(db):
    without = search(db, "calidad", synonyms=False, rank_limit=5)
    assert without.ranked is True
    result = search(db, "calidad", synonyms=True, rank_limit=5)
    assert result.ranked is False
    # El recuento sale del índice: con un sinónimo de varias palabras cuenta también el
    # fragmento 7 ("eficiencia … interna", no seguidas). Es un máximo, y el aviso lo dice.
    assert result.total == 7 and result.total_is_upper_bound is True
    (notice,) = [w for w in result.warnings if "sin ordenar por relevancia" in w]
    assert notice.startswith('"calidad" (con sus sinónimos) aparece en hasta 7 fragmentos')
    # Los resultados mostrados sí cumplen la frase: el 6, no el 7.
    assert ("DOC-100", 6) in _refs(result) and ("DOC-100", 7) not in _refs(result)


def test_no_limit_always_ranks(db):
    assert search(db, "calidad", rank_limit=None).ranked is True
    assert search(db, "calidad", rank_limit=0).ranked is True


def test_unranked_respects_exclusions_and_the_result_limit(db):
    result = search(db, "calidad -rural", synonyms=False, rank_limit=2, limit=2)
    assert result.ranked is False
    # Alternando documentos; el fragmento 1 de DOC-101 («escuela rural») queda fuera.
    assert _refs(result) == [("DOC-100", 1), ("DOC-101", 2)]
    assert all("rural" not in h.text for h in result.hits)


def test_rank_notice_wording():
    notice = rank_notice("calidad", 18711, synonyms_added=False, upper_bound=False, has_phrase=False)
    assert notice == (
        '"calidad" aparece en 18.711 fragmentos: demasiados para ordenarlos por relevancia, así que '
        "se muestran sin ordenar por relevancia, alternando documentos. Para afinar, añade otra "
        "palabra o escribe una frase exacta entre comillas, o elige un documento (abajo, cuántos "
        "hay en cada uno)."
    )
    notice = rank_notice("calidad de la educación", 2500, synonyms_added=False, upper_bound=False,
                         has_phrase=False)  # fmt: skip
    assert notice.endswith(
        "Para afinar, búscalas como frase exacta, entre comillas: «calidad de la educación», "
        "o elige un documento (abajo, cuántos hay en cada uno)."
    )
    notice = rank_notice("«calidad de la educación»", 1200, synonyms_added=False, upper_bound=True,
                         has_phrase=True)  # fmt: skip
    assert "aparece en hasta 1.200 fragmentos" in notice
    assert notice.endswith("Para afinar, alarga la frase o elige un documento (abajo, cuántos hay en cada uno).")


# --- D y E: búsqueda aproximada con corte -------------------------------------------------------


def test_approximate_status(db):
    assert search(db, "calidad", approximate=False).approximate_status == "off"
    assert search(db, "calidad", limit=2).approximate_status == "not_needed"
    result = search(db, "eficiensia internna del sistemma")
    assert result.approximate_status == "done"
    assert result.hits and result.hits[0].source == engine.APPROXIMATE


@pytest.fixture
def slow_approximate(monkeypatch):
    """Hace que la consulta aproximada tarde al menos 0,5 s."""
    original = engine._approximate_statement

    def slow(*args, **kwargs):
        return sql.SQL("SELECT s.* FROM pg_sleep(0.5), ({}) AS s").format(original(*args, **kwargs))

    monkeypatch.setattr(engine, "_approximate_statement", slow)


def test_a_slow_approximate_search_is_cut_and_says_so(db, slow_approximate):
    (before,) = db.execute("SHOW statement_timeout").fetchone()
    result = search(db, "eficiensia internna del sistemma", approximate_timeout_ms=100)
    assert result.approximate_status == "cut"
    assert result.approximate_total is None
    assert not any(h.source == engine.APPROXIMATE for h in result.hits)
    (notice,) = [w for w in result.warnings if "se cortó" in w]
    assert "sin límite de tiempo" in notice and "eligiendo uno o más documentos" in notice
    # La conexión sigue usable y el límite general vuelve a su valor.
    assert db.execute("SHOW statement_timeout").fetchone() == (before,)
    assert db.execute("SELECT 1").fetchone() == (1,)


def test_cut_with_documents_offers_to_run_it_in_those_documents(db, slow_approximate):
    result = search(db, "eficiensia internna", doc_ids=["DOC-100"], approximate_timeout_ms=100)
    assert result.approximate_status == "cut"
    (notice,) = [w for w in result.warnings if "se cortó" in w]
    assert "en los documentos elegidos" in notice


def test_full_approximate_search_needs_documents_and_has_no_cut(db, slow_approximate):
    with pytest.raises(QueryError, match="elige uno o más documentos"):
        search(db, "eficiensia internna del sistemma", approximate_full=True)
    result = search(db, "eficiensia internna del sistemma", doc_ids=["DOC-100"],
                    approximate_full=True, approximate_timeout_ms=100)  # fmt: skip
    assert result.approximate_status == "done"
    assert result.hits and result.hits[0].source == engine.APPROXIMATE
    assert not any("se cortó" in w for w in result.warnings)


def test_a_fast_approximate_search_is_not_cut(db):
    result = search(db, "eficiensia internna del sistemma", approximate_timeout_ms=2000)
    assert result.approximate_status == "done"
