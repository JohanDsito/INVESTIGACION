"""Orden de los resultados sin inflar por la doble forma (prueba obligatoria del Paso 3, CLAUDE.md §14).

``es_tsvector`` guarda cada palabra con dos raíces (A sin tildes, B con tildes) y en dos
posiciones (``||`` desplaza las de B). ``ts_rank`` y ``ts_rank_cd`` cuentan por eso distinto
la misma aparición según se escriba con o sin tilde: "sociologia" en el texto puntúa más que
"sociología" (verificado al planear la tarea 1). ``es_rank`` cuenta cada palabra de la consulta
una vez por posición del texto original, con saturación y normalización por longitud.
"""

import psycopg
import pytest

pytestmark = pytest.mark.postgres


def _rank(conn, body, *words):
    """Puntuación de ``body`` para una consulta de una o más palabras."""
    return conn.execute(
        "SELECT es_rank(%s, q.lexemes, q.word_of) FROM es_query_words(%s) AS q",
        (body, list(words)),
    ).fetchone()[0]


@pytest.fixture
def conn(migrated_db):
    with psycopg.connect(migrated_db) as connection:
        yield connection


# Mismas apariciones; en un texto coinciden las dos raíces, en el otro solo una.
SAME_OCCURRENCES = [
    ("sociologia", "La sociología reflexiva de Bourdieu", "La sociologia reflexiva de Bourdieu"),
    ("sociología", "La sociología reflexiva de Bourdieu", "La sociologia reflexiva de Bourdieu"),
    ("educación", "La educación pública en Colombia", "La educacion pública en Colombia"),
    ("educacion", "La educación pública en Colombia", "La educacion pública en Colombia"),
    ("política", "La política educativa del Estado", "La politica educativa del Estado"),
    ("régimen", "El régimen escolar colombiano", "El regimen escolar colombiano"),
    ("objetivación", "La objetivación participante", "La objetivacion participante"),
    ("escolar", "El escolar pobre del campo", "Los escolares pobres del campo"),
    ("evaluaciones", "Las evaluaciones del sistema", "La evaluación del sistema"),
]


@pytest.mark.parametrize(("query", "text_a", "text_b"), SAME_OCCURRENCES)
def test_double_form_does_not_inflate_the_rank(conn, query, text_a, text_b):
    rank_a, rank_b = _rank(conn, text_a, query), _rank(conn, text_b, query)
    assert rank_a > 0
    assert rank_a == pytest.approx(rank_b, rel=1e-9)


def test_standard_ts_rank_cd_does_inflate(conn):
    """Por qué no se usa ts_rank_cd: si PostgreSQL lo corrigiera, esta prueba avisaría."""
    ranks = [
        conn.execute(
            "SELECT ts_rank_cd(es_tsvector(%s), es_tsquery('sociologia'))", (text,)
        ).fetchone()[0]
        for text in ("La sociología reflexiva", "La sociologia reflexiva")
    ]
    assert ranks[0] != ranks[1]


def test_more_occurrences_rank_higher(conn):
    once = _rank(conn, "el campo escolar y la escuela rural", "campo")
    twice = _rank(conn, "el campo escolar y el campo rural", "campo")
    assert twice > once


def test_repetition_saturates(conn):
    both_words = _rank(conn, "campo escolar " + "texto " * 8, "campo", "escolar")
    one_word_many_times = _rank(conn, "campo " * 10, "campo", "escolar")
    assert both_words > one_word_many_times


def test_shorter_text_ranks_higher_with_the_same_occurrences(conn):
    short = _rank(conn, "El campo escolar.", "campo")
    long = _rank(conn, "El campo escolar. " + "Otra frase sin relación con nada. " * 20, "campo")
    assert short > long


def test_no_match_and_stopwords_rank_zero(conn):
    assert _rank(conn, "La sociología reflexiva", "economía") == 0
    assert _rank(conn, "La sociología reflexiva", "la") == 0  # palabra vacía: sin formas
    assert _rank(conn, "", "sociología") == 0


def test_query_words_pair_each_lexeme_with_its_word(conn):
    lexemes, word_of = conn.execute(
        "SELECT lexemes, word_of FROM es_query_words(ARRAY['educación', 'la', 'campo'])"
    ).fetchone()
    assert sorted(zip(word_of, lexemes)) == [(1, "educ"), (1, "educacion"), (3, "camp")]
    assert conn.execute("SELECT lexemes FROM es_query_words('{}')").fetchone()[0] == []


def test_query_lexemes_are_extracted_from_the_tsquery(conn):
    lexemes = conn.execute("SELECT es_query_lexemes(es_tsquery('educación'))").fetchone()[0]
    assert sorted(lexemes) == ["educ", "educacion"]
    assert conn.execute("SELECT es_query_lexemes(''::tsquery)").fetchone()[0] == []
