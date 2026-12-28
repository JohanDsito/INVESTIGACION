"""Expansión de la consulta con sinónimos (tarea 5 del Paso 3, CLAUDE.md §14, decisión 6).

- Activos por defecto, mostrando qué se añadió, con opción de desactivarlos.
- Un sinónimo de varias palabras se busca como frase.
- El menos excluye solo la palabra escrita, no sus sinónimos (no se expande).
- Un término de la consulta se reconoce sin distinguir tildes ni mayúsculas (``f_norm_term``)
  y por la coincidencia más larga; una frase entre comillas se expande si es un término.
- Orden sin inflar: cada término con sus sinónimos cuenta como una unidad (la mejor
  alternativa, con la puntuación media de sus palabras), con el peso de las palabras escritas.
- Los sinónimos pesan menos que lo escrito: factor configurable, 0,7 por defecto
  (decisión del 23 dic. 2026).
- Singular y plural: "calidades" e "instituciones" activan "calidad" e "institución"
  (quitando "-s" o "-es", sin raíces: "educativa" no activa "educación").

Los términos de las pruebas son inventados para la prueba (la lista real está pendiente con
el cliente, CLAUDE.md §10).
"""

import psycopg
import pytest

from api.search.compile import compile_query
from api.search.engine import search
from api.search.query import parse_query

pytestmark = pytest.mark.postgres

PAGES = [
    "La calidad del sistema escolar en Colombia.",  # 1: el término escrito
    "La eficiencia interna del sistema en Colombia.",  # 2: sinónimo de dos palabras, seguidas
    "La eficiencia del sistema es interna en Colombia.",  # 3: las dos palabras, pero no seguidas
    "El rendimiento escolar en Colombia.",  # 4: otro sinónimo
    "Los resultados de las pruebas en Colombia.",  # 5: sinónimo de otro grupo
    "Nada de esto en Colombia.",  # 6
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


def _group(conn, label, *terms):
    (gid,) = conn.execute("INSERT INTO synonym_groups (label) VALUES (%s) RETURNING id", (label,)).fetchone()
    for term in terms:
        conn.execute("INSERT INTO synonym_terms (group_id, term) VALUES (%s, %s)", (gid, term))


@pytest.fixture
def db(migrated_db, make_document):
    from api.db.load_json import load_document

    with psycopg.connect(migrated_db) as conn:
        load_document(conn, _doc(make_document, "DOC-100", "a", PAGES))
        _group(conn, "calidad", "calidad", "calidad de la educación", "eficiencia interna", "rendimiento escolar")
        _group(conn, "evaluación", "rendimiento escolar", "resultados de las pruebas")
        _group(conn, "institución", "institución", "establecimiento educativo")
        _group(conn, "educación", "educación", "instrucción pública")
        conn.commit()
        yield conn


def _pages(result):
    return [h.chunk_index for h in result.hits]


def _expansions(result):
    return [(e.written, e.added) for e in result.query.expansions]


def test_synonyms_are_searched_by_default(db):
    result = search(db, "calidad", approximate=False)
    assert sorted(_pages(result)) == [1, 2, 4]
    assert _expansions(result) == [
        ("calidad", ("calidad de la educación", "eficiencia interna", "rendimiento escolar"))
    ]
    assert result.notes == (
        "«calidad»: también se buscó «calidad de la educación», «eficiencia interna», «rendimiento escolar».",
    )


def test_multiword_synonyms_are_searched_as_phrases(db):
    assert 3 not in _pages(search(db, "calidad", approximate=False))


def test_synonyms_can_be_turned_off(db):
    result = search(db, "calidad", approximate=False, synonyms=False)
    assert _pages(result) == [1]
    assert result.query.expansions == () and result.notes == ()


def test_synonyms_weigh_less_and_do_not_inflate(db):
    """Página 1 ("calidad") y página 2 ("eficiencia interna") tienen igual longitud."""
    hits = {h.chunk_index: h for h in search(db, "calidad", approximate=False).hits}
    assert hits[2].score == pytest.approx(0.7 * hits[1].score, rel=1e-9)  # no el doble: dos palabras


def test_synonym_weight_is_configurable(db):
    hits = {h.chunk_index: h for h in search(db, "calidad", approximate=False, synonym_weight=1.0).hits}
    assert hits[1].score == pytest.approx(hits[2].score, rel=1e-9)
    pages = _pages(search(db, "calidad", approximate=False, synonym_weight=1.0))
    assert pages.index(1) < pages.index(2)  # empate: va primero la palabra tal como se escribió
    with pytest.raises(ValueError):
        search(db, "calidad", synonym_weight=1.5)


SCHOOL = {
    1: "El sistema escolar de Colombia.",
    2: "La escuela de Colombia, la escuela rural y la escuela urbana.",
    3: "El sistema escolar aparece una sola vez en este pasaje largo. "
    + "Los maestros discutieron largamente sobre la reforma curricular, los presupuestos "
    "regionales y la formación docente. " * 10,
    4: "La escuela, la escuela y la escuela.",
}


def test_written_term_ranks_above_a_synonym_unless_the_synonym_is_clearly_more_relevant(
    migrated_db, make_document
):
    from api.db.load_json import load_document

    with psycopg.connect(migrated_db) as conn:
        load_document(conn, _doc(make_document, "DOC-200", "c", list(SCHOOL.values())))
        _group(conn, "escuela", "sistema escolar", "escuela")
        pages = _pages(search(conn, "sistema escolar", approximate=False))
    assert sorted(pages) == [1, 2, 3, 4]
    # Longitud parecida: lo escrito (una vez) va por encima de "escuela" (tres veces).
    assert pages.index(1) < pages.index(2)
    # Claramente más relevante: un pasaje corto centrado en "escuela" frente a una sola
    # mención de lo escrito en un pasaje largo.
    assert pages.index(4) < pages.index(3)


def test_plural_activates_the_singular_term(db):
    result = search(db, "calidades", approximate=False)
    assert _expansions(result) == [
        ("calidades", ("calidad de la educación", "eficiencia interna", "rendimiento escolar"))
    ]
    assert sorted(_pages(result)) == [1, 2, 4]
    assert _expansions(search(db, "instituciones", approximate=False)) == [
        ("instituciones", ("establecimiento educativo",))
    ]
    assert _expansions(search(db, "rendimientos escolares", approximate=False))[0][0] == "rendimientos escolares"
    assert _expansions(search(db, '"Eficiencias Internas"', approximate=False))[0][0] == "Eficiencias Internas"


def test_word_families_do_not_activate_synonyms(db):
    """Sin raíces: "educativa" no es "educación" (aunque la búsqueda por raíz los junte)."""
    assert search(db, "educativa", approximate=False).query.expansions == ()
    assert search(db, "educacional", approximate=False).query.expansions == ()
    assert _expansions(search(db, "educaciones", approximate=False)) == [("educaciones", ("instrucción pública",))]


def test_without_matching_terms_the_rank_is_unchanged(db):
    with_synonyms = search(db, "sistema Colombia", approximate=False)
    assert with_synonyms.query.expansions == ()
    expected = db.execute(
        "SELECT c.chunk_index, es_rank(c.text, q.lexemes, q.word_of) FROM chunks c, "
        "es_query_words(ARRAY['sistema', 'Colombia']) q WHERE c.chunk_index IN (1, 2, 3)"
    ).fetchall()
    scores = {h.chunk_index: h.score for h in with_synonyms.hits}
    for index, score in expected:
        assert scores[index] == pytest.approx(score, rel=1e-9)


def test_terms_are_recognized_ignoring_accents_and_case(db):
    assert _expansions(search(db, "CÁLIDAD", approximate=False))[0][0] == "CÁLIDAD"
    # Sin comillas, lo escrito busca sus palabras en cualquier orden (página 3); los
    # sinónimos de varias palabras, como frase.
    assert sorted(_pages(search(db, "Eficiéncia  Interna", approximate=False))) == [1, 2, 3, 4]


def test_longest_term_wins(db):
    result = search(db, "calidad de la educación Colombia", approximate=False)
    assert _expansions(result) == [
        ("calidad de la educación", ("calidad", "eficiencia interna", "rendimiento escolar"))
    ]
    assert sorted(_pages(result)) == [1, 2, 4]


def test_a_term_in_two_groups_gets_both(db):
    result = search(db, "rendimiento escolar", approximate=False)
    assert _expansions(result) == [
        ("rendimiento escolar",
         ("calidad", "calidad de la educación", "eficiencia interna", "resultados de las pruebas"))
    ]  # fmt: skip
    assert sorted(_pages(result)) == [1, 2, 4, 5]


def test_the_rest_of_the_query_still_applies(db):
    assert sorted(_pages(search(db, "calidad sistema", approximate=False))) == [1, 2]


def test_quoted_term_is_expanded_but_not_a_term_inside_a_phrase(db):
    assert sorted(_pages(search(db, '"eficiencia interna"', approximate=False))) == [1, 2, 4]
    result = search(db, '"calidad del sistema"', approximate=False)
    assert result.query.expansions == () and _pages(result) == [1]


def test_minus_excludes_only_the_written_word(db):
    result = search(db, "Colombia -calidad", approximate=False)
    assert result.query.expansions == ()
    assert sorted(_pages(result)) == [2, 3, 4, 5, 6]


def test_synonym_words_are_highlighted(db):
    hit = next(h for h in search(db, "calidad", approximate=False).hits if h.chunk_index == 2)
    assert [hit.text[a:b] for a, b in hit.highlights] == ["eficiencia", "interna"]


def test_exact_word_tie_break_counts_only_written_words(db):
    hits = {h.chunk_index: h for h in search(db, "calidad", approximate=False).hits}
    assert (hits[1].exact_words, hits[2].exact_words, hits[4].exact_words) == (1, 0, 0)


def test_approximate_hits_do_not_repeat_synonym_matches(db):
    result = search(db, "calidad")
    assert sorted(h.chunk_index for h in result.hits if h.source == "coincidencia exacta") == [1, 2, 4]
    assert all(h.chunk_index not in (1, 2, 4) for h in result.hits if h.source == "aproximada")


def test_compile_without_synonym_tables_content(migrated_db):
    with psycopg.connect(migrated_db) as conn:
        compiled = compile_query(conn, parse_query("calidad"))
    assert compiled.expansions == ()


# --- es_rank_groups: orden con alternativas ----------------------------------------------------


def _groups_rank(conn, body, lexemes, slot, alt, clause, weight, factor=None):
    factor = factor if factor is not None else [1.0] * len(lexemes)
    return conn.execute(
        "SELECT es_rank_groups(%s, %s::text[], %s::int[], %s::int[], %s::int[], %s::float8[], %s::float8[])",
        (body, lexemes, slot, alt, clause, weight, factor),
    ).fetchone()[0]


@pytest.mark.parametrize(
    ("body", "words"),
    [
        ("La sociología reflexiva de Bourdieu y la sociología", ["sociologia", "reflexiva"]),
        ("El capital cultural de la familia obrera", ["capital", "cultural", "obrera"]),
        ("Nada que ver", ["capital"]),
    ],
)
def test_groups_rank_equals_es_rank_when_each_word_is_its_own_group(db, body, words):
    lexemes, slots = db.execute("SELECT lexemes, word_of FROM es_query_words(%s)", (words,)).fetchone()
    expected = db.execute("SELECT es_rank(%s, %s::text[], %s::int[])", (body, lexemes, slots)).fetchone()[0]
    got = _groups_rank(db, body, lexemes, slots, slots, slots, [1.0] * len(slots))
    assert got == pytest.approx(expected, rel=1e-9)


def test_groups_rank_takes_the_best_alternative_by_mean(db):
    """Cláusula 1 = "calidad" (alternativa 1) o "eficiencia interna" (alternativa 2), peso 1."""
    lexemes, slots = db.execute(
        "SELECT lexemes, word_of FROM es_query_words(ARRAY['calidad', 'eficiencia', 'interna'])"
    ).fetchone()
    alts = [1 if s == 1 else 2 for s in slots]
    full = (lexemes, slots, alts, [1] * len(slots), [1.0] * len(slots))
    only_first = ([l for l, s in zip(lexemes, slots) if s == 1], [1], [1], [1], [1.0])

    def rank(body, args=full):
        return _groups_rank(db, body, *args)

    one = rank("La calidad del sistema")
    assert one > 0
    assert rank("La eficiencia interna del sistemas") == pytest.approx(rank("La calidad del sistema escolar"))
    assert rank("La eficiencia del sistema") == pytest.approx(one / 2)  # media: falta una palabra
    both = "La calidad y la eficiencia interna"
    assert rank(both) == pytest.approx(rank(both, only_first))  # la mejor, no la suma


def test_groups_rank_weights_each_clause(db):
    lexemes, slots = db.execute("SELECT lexemes, word_of FROM es_query_words(ARRAY['calidad'])").fetchone()
    body = "La calidad del sistema"
    single = _groups_rank(db, body, lexemes, slots, slots, slots, [1.0] * len(slots))
    double = _groups_rank(db, body, lexemes, slots, slots, slots, [2.0] * len(slots))
    assert double == pytest.approx(2 * single)


def test_groups_rank_applies_the_alternative_factor(db):
    lexemes, slots = db.execute(
        "SELECT lexemes, word_of FROM es_query_words(ARRAY['calidad', 'escuela'])"
    ).fetchone()
    alts = list(slots)  # dos alternativas de una cláusula: "calidad" (escrita) y "escuela"
    args = (lexemes, slots, alts, [1] * len(slots), [1.0] * len(slots))
    factor = [1.0 if s == 1 else 0.7 for s in slots]
    written = _groups_rank(db, "La calidad del sistema", *args, factor)
    synonym = _groups_rank(db, "La escuela del sistema", *args, factor)
    assert synonym == pytest.approx(0.7 * written)


# --- Sinónimos borrados con marca (0019, decisión del 28 dic. 2026) -------------------------------


def test_a_deleted_synonym_does_not_expand_the_search(db):
    db.execute("UPDATE synonym_terms SET deleted_at = now() WHERE term = 'eficiencia interna'")
    result = search(db, "calidad", approximate=False)
    assert sorted(_pages(result)) == [1, 4]  # sin la página 2 («eficiencia interna»)
    assert _expansions(result) == [("calidad", ("calidad de la educación", "rendimiento escolar"))]


def test_a_deleted_group_does_not_expand_the_search(db):
    db.execute("UPDATE synonym_groups SET deleted_at = now() WHERE label = 'calidad'")
    result = search(db, "calidad", approximate=False)
    assert _pages(result) == [1]
    assert result.query.expansions == () and result.notes == ()
    # «rendimiento escolar» sigue en el grupo «evaluación», que no se borró
    assert _expansions(search(db, "rendimiento escolar", approximate=False)) == [
        ("rendimiento escolar", ("resultados de las pruebas",))
    ]


def test_a_deleted_term_is_not_recognized_in_the_query(db):
    """Un término borrado no se reconoce: no tapa a uno más corto que sí tiene sinónimos."""
    db.execute("UPDATE synonym_terms SET deleted_at = now() WHERE term = 'calidad de la educación'")
    result = search(db, "calidad de la educación", approximate=False)
    assert [e.written for e in result.query.expansions] == ["calidad", "educación"]
