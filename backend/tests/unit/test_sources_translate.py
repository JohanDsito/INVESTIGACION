"""Traducción de la consulta con el glosario (CLAUDE.md §19, tarea 2). Sin red ni base."""

from __future__ import annotations

import pytest

from api.sources.translate import GlossaryEntry, translate


def entry(id_, es, en, status="proposed"):
    return GlossaryEntry(id=id_, term_es=es, term_en=en, status=status)


GLOSSARY = [
    entry(1, "calidad de la educación", "education quality"),
    entry(2, "calidad de la educación", "quality of education"),
    entry(3, "calidad", "quality", "confirmed"),
    entry(4, "educación", "education", "confirmed"),
    entry(5, "evaluación docente", "teacher evaluation"),
    entry(6, "evaluación", "evaluation"),
    entry(7, "docente", "teacher"),
    entry(8, "pruebas Saber", "Saber tests"),
    entry(9, "acreditación de alta calidad", "high quality accreditation"),
    entry(10, "educación rural", "rural education", "confirmed"),
    entry(11, "deserción escolar", "school dropout"),
]


# --- Términos del glosario ------------------------------------------------------------------


def test_longest_term_wins():
    t = translate("calidad de la educación", GLOSSARY)
    assert t.query == "education quality"
    assert [u.term_es for u in t.used] == ["calidad de la educación"]


def test_words_without_a_longer_term_are_translated_one_by_one():
    t = translate("calidad educación", GLOSSARY)
    assert t.query == "quality education"


def test_accents_and_case_are_ignored():
    t = translate("CALIDAD DE LA EDUCACION", GLOSSARY)
    assert t.query == "education quality"
    t = translate("Evaluacion Docente", GLOSSARY)
    assert t.query == "teacher evaluation"


def test_first_english_term_is_used_and_a_confirmed_one_wins():
    assert translate("calidad de la educación", GLOSSARY).query == "education quality"
    confirmed_second = [*GLOSSARY[:1], entry(2, "calidad de la educación", "quality of education", "confirmed")]
    assert translate("calidad de la educación", confirmed_second).query == "quality of education"


def test_plural_of_a_term_is_recognized_but_exact_match_comes_first():
    t = translate("evaluaciones docentes", GLOSSARY)
    assert t.query == "teacher evaluation"
    assert t.dropped == ()
    with_plural = [*GLOSSARY, entry(20, "docentes", "teachers")]
    assert translate("docentes", with_plural).query == "teachers"


def test_used_terms_say_which_are_proposed():
    t = translate("calidad de la educación y educación rural", GLOSSARY)
    assert t.query == "education quality rural education"
    assert [(u.term_es, u.status) for u in t.used] == [
        ("calidad de la educación", "proposed"),
        ("educación rural", "confirmed"),
    ]
    assert [u.written for u in t.proposed] == ["calidad de la educación"]
    assert [u.term_en for u in t.proposed] == ["education quality"]


def test_order_follows_the_spanish_query():
    t = translate("educación rural calidad", GLOSSARY)
    assert t.query == "rural education quality"


# --- Palabras que no están en el glosario (ajuste aprobado el 27 dic. 2026) -----------------


def test_word_not_in_glossary_is_dropped_with_a_notice():
    t = translate("gestión de la calidad", GLOSSARY)
    assert t.query == "quality"
    assert t.dropped == ("gestión",)
    assert "No se incluyó «gestión» en la búsqueda en inglés: no está en el glosario." in t.notices


def test_several_dropped_words_share_one_notice():
    t = translate("gestión escolar calidad gestión", GLOSSARY)
    assert t.dropped == ("gestión", "escolar")
    assert (
        "No se incluyeron «gestión» y «escolar» en la búsqueda en inglés: no están en el glosario."
        in t.notices
    )


def test_function_words_are_dropped_silently():
    t = translate("calidad en la educación de los docentes", GLOSSARY)
    assert t.query == "quality education teacher"
    assert t.dropped == ()
    assert t.notices == ()


def test_punctuation_around_a_word_does_not_hide_it():
    t = translate("calidad, educación.", GLOSSARY)
    assert t.query == "quality education"


# --- Nombres propios y siglas (excepción aprobada) ------------------------------------------


@pytest.mark.parametrize("name", ["Colombia", "ICFES", "PISA", "OCDE", "Bogotá"])
def test_proper_nouns_and_acronyms_are_kept(name):
    t = translate(f"calidad de la educación {name}", GLOSSARY)
    assert t.query == f"education quality {name}"
    assert t.kept == (name,)
    assert t.dropped == ()
    assert f"Se dejó igual en la búsqueda en inglés: «{name}» (nombre propio o sigla)." in t.notices


def test_glossary_comes_before_the_capital_letter_rule():
    t = translate("Calidad de la educación Colombia", GLOSSARY)
    assert t.query == "education quality Colombia"
    assert t.kept == ("Colombia",)


def test_capital_of_the_first_word_is_not_a_proper_noun():
    """Ajuste del 28 dic. 2026: «Gestión escolar» no pasa «Gestión» como nombre propio."""
    t = translate("Gestión escolar", GLOSSARY)
    assert t.query == ""
    assert t.kept == ()
    assert t.dropped == ("Gestión", "escolar")
    t = translate("Gestión de la calidad Colombia", GLOSSARY)
    assert t.query == "quality Colombia"
    assert t.kept == ("Colombia",)
    assert t.dropped == ("Gestión",)


def test_first_word_in_a_phrase_or_exclusion_at_the_start_is_also_the_start():
    assert translate('"Gestión docente"', GLOSSARY).dropped == ("Gestión",)
    assert translate("-Gestión calidad", GLOSSARY).dropped == ("Gestión",)


def test_acronym_as_first_word_is_kept():
    t = translate("ICFES calidad", GLOSSARY)
    assert t.query == "ICFES quality"
    assert t.kept == ("ICFES",)


def test_one_capital_letter_is_not_an_acronym():
    t = translate("Y calidad", [*GLOSSARY])
    assert t.query == "quality"  # «y» es palabra vacía
    t = translate("A1 calidad", GLOSSARY)
    assert t.kept == () and t.dropped == ("A1",)


def test_country_at_the_start_is_kept_by_the_glossary():
    """«Colombia evaluación docente»: Colombia se mantiene porque está en el glosario."""
    with_names = [*GLOSSARY, entry(30, "Colombia", "Colombia"), entry(31, "OCDE", "OECD")]
    t = translate("Colombia evaluación docente", with_names)
    assert t.query == "Colombia teacher evaluation"
    assert t.kept == ()
    assert [u.term_es for u in t.used] == ["Colombia", "evaluación docente"]
    assert translate("Colombia evaluación docente", GLOSSARY).dropped == ("Colombia",)
    assert translate("OCDE calidad", with_names).query == "OECD quality"


def test_lowercase_country_is_not_a_proper_noun():
    t = translate("calidad colombia", GLOSSARY)
    assert t.query == "quality"
    assert t.dropped == ("colombia",)


def test_numbers_are_kept_without_notice():
    t = translate("deserción escolar 1990 2000-2010", GLOSSARY)
    assert t.query == "school dropout 1990 2000-2010"
    assert t.kept == ()
    assert t.notices == ()


# --- Frases y exclusiones -------------------------------------------------------------------


def test_phrase_fully_in_glossary_stays_a_phrase():
    t = translate('"calidad de la educación" Colombia', GLOSSARY)
    assert t.query == '"education quality" Colombia'


@pytest.mark.parametrize("quoted", ["“evaluación docente”", "«evaluación docente»"])
def test_curly_and_latin_quotes(quoted):
    assert translate(quoted, GLOSSARY).query == '"teacher evaluation"'


def test_phrase_with_a_missing_word_loses_its_quotes():
    t = translate('"gestión de la calidad"', GLOSSARY)
    assert t.query == "quality"
    assert t.dropped == ("gestión",)
    assert (
        "La frase «gestión de la calidad» se buscó en inglés sin comillas: no está completa en el glosario."
        in t.notices
    )


def test_excluded_word_is_translated():
    t = translate("calidad -docente", GLOSSARY)
    assert t.query == "quality -teacher"


def test_excluded_proper_noun_is_kept():
    assert translate("calidad -Bogotá", GLOSSARY).query == "quality -Bogotá"


def test_excluded_word_not_in_glossary_is_dropped():
    t = translate("calidad -gestión", GLOSSARY)
    assert t.query == "quality"
    assert t.dropped == ("gestión",)


def test_excluded_phrase_is_translated_only_if_complete():
    assert translate('calidad -"evaluación docente"', GLOSSARY).query == 'quality -"teacher evaluation"'
    t = translate('calidad -"gestión docente"', GLOSSARY)
    assert t.query == "quality"
    assert t.dropped == ("gestión",)
    assert any("«gestión docente»" in n and "no se excluyó" in n for n in t.notices)


# --- Sin traducción posible -----------------------------------------------------------------


def test_nothing_in_glossary_gives_an_empty_query_and_a_notice():
    t = translate("gestión escolar", GLOSSARY)
    assert t.query == ""
    assert t.is_empty
    assert (
        "No se hizo la búsqueda en inglés: ninguna palabra de la consulta está en el glosario."
        in t.notices
    )


def test_only_exclusions_is_empty():
    t = translate("-docente", GLOSSARY)
    assert t.query == "-teacher"
    assert t.is_empty


def test_same_as_source_when_nothing_changed():
    assert translate("ICFES PISA", GLOSSARY).same_as_source
    assert not translate("calidad Colombia", GLOSSARY).same_as_source


def test_empty_glossary():
    t = translate("calidad Colombia", [])
    assert t.query == "Colombia"
    assert t.dropped == ("calidad",)


def test_quotes_in_an_english_term_do_not_break_the_query():
    t = translate('"calidad"', [entry(1, "calidad", 'quality "x"')])
    assert t.query == '"quality x"'
