"""Intérprete de consultas: palabras, "frases" y -exclusiones (CLAUDE.md §14)."""

import pytest

from api.search.query import parse_query


def test_plain_words():
    q = parse_query("capital cultural")
    assert q.words == "capital cultural"
    assert q.phrases == () and q.excluded_words == () and q.excluded_phrases == ()
    assert q.warnings == ()


def test_phrase_and_words():
    q = parse_query('"capital cultural" escuela')
    assert q.phrases == ("capital cultural",)
    assert q.words == "escuela"


@pytest.mark.parametrize("text", ["“capital cultural”", "«capital cultural»", '"capital cultural"'])
def test_typographic_quotes(text):
    assert parse_query(text).phrases == ("capital cultural",)


def test_excluded_word():
    q = parse_query("educación -religión")
    assert q.words == "educación"
    assert q.excluded_words == ("religión",)


def test_excluded_phrase():
    q = parse_query('educación -"escuela normal"')
    assert q.words == "educación"
    assert q.excluded_phrases == ("escuela normal",)


def test_hyphen_inside_a_word_is_not_an_exclusion():
    q = parse_query("socio-económico calidad-eficiencia")
    assert q.words == "socio-económico calidad-eficiencia"
    assert q.excluded_words == ()


def test_lone_minus_is_ignored():
    q = parse_query("- educación")
    assert q.words == "educación"
    assert q.excluded_words == ()


def test_minus_inside_a_phrase_is_text():
    q = parse_query('"capital -cultural"')
    assert q.phrases == ("capital -cultural",)
    assert q.excluded_words == ()


def test_unclosed_quote_takes_the_rest_as_a_phrase_and_warns():
    q = parse_query('escuela "capital cultural')
    assert q.words == "escuela"
    assert q.phrases == ("capital cultural",)
    assert any("comillas" in w for w in q.warnings)


def test_empty_quotes_are_ignored():
    q = parse_query('"" escuela "  "')
    assert q.phrases == ()
    assert q.words == "escuela"


def test_spaces_are_normalized():
    q = parse_query('  capital \t  cultural  "  la   escuela  " ')
    assert q.words == "capital cultural"
    assert q.phrases == ("la escuela",)


def test_quote_glued_to_a_word_still_opens_a_phrase():
    q = parse_query('escuela"capital cultural"')
    assert q.words == "escuela"
    assert q.phrases == ("capital cultural",)


def test_several_phrases_keep_their_order():
    q = parse_query('"campo escolar" y "capital cultural"')
    assert q.phrases == ("campo escolar", "capital cultural")
    assert q.words == "y"


def test_empty_query():
    q = parse_query("   ")
    assert q.is_empty
    assert not parse_query("escuela").is_empty
    assert parse_query("-escuela").is_empty  # solo exclusiones: nada que buscar
