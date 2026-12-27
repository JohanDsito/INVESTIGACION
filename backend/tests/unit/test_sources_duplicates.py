"""Posibles duplicados entre fuentes (CLAUDE.md §17, decisión del 27 dic. 2026).

Nada se une ni se esconde: cada registro de cada fuente es un resultado, y los parecidos llevan una
etiqueta con el motivo y el número del resultado con el que se parecen. El investigador decide.
"""

from api.sources.duplicates import duplicate_label, label_duplicates, normalize_title
from api.sources.model import Access, SourcePage, SourceResult


def r(source, rank, title, year=2001, doi=None, sid=None, url=None):
    return SourceResult(
        source=source, source_id=sid or f"{source}-{rank}", rank=rank, title=title, authors=("A",), more_authors=0,
        year=year, venue=None, doc_type=None, language=None, doi=doi, access=Access.FREE, url=url, free_url=None,
    )  # fmt: skip


def page(source, *results):
    return SourcePage(source, len(results), tuple(results))


def summary(listed):
    """(número, id en la fuente, motivo, número del parecido) de cada resultado, en el orden mostrado."""
    return [
        (x.number, x.result.source_id, x.duplicate.reason if x.duplicate else None, x.duplicate.of if x.duplicate else None)
        for x in listed
    ]  # fmt: skip


def test_titles_are_compared_without_case_accents_or_punctuation():
    assert normalize_title("Calidad de la Educación: ¿un problema?") == normalize_title("calidad de la educacion un problema")


def test_sources_alternate_each_in_its_own_order_and_nothing_is_marked():
    listed = label_duplicates([
        page("openalex", r("openalex", 1, "Uno A"), r("openalex", 2, "Dos A"), r("openalex", 3, "Tres A")),
        page("worldbank", r("worldbank", 1, "Uno B")),
    ])  # fmt: skip
    assert summary(listed) == [
        (1, "openalex-1", None, None), (2, "worldbank-1", None, None),
        (3, "openalex-2", None, None), (4, "openalex-3", None, None),
    ]  # fmt: skip


def test_the_same_doi_in_both_sources_is_marked_and_both_are_kept():
    listed = label_duplicates([
        page("openalex", r("openalex", 1, "Título en OpenAlex", doi="10.1234/x")),
        page("worldbank", r("worldbank", 1, "Otro título", doi="10.1234/x")),
    ])  # fmt: skip
    assert summary(listed) == [(1, "openalex-1", None, None), (2, "worldbank-1", "same_doi", 1)]


def test_a_possible_duplicate_is_shown_right_after_the_one_it_resembles():
    listed = label_duplicates([
        page("openalex", r("openalex", 1, "Determinantes de la calidad", year=2001), r("openalex", 2, "Determinantes de la Calidad", year=2001)),
        page("worldbank", r("worldbank", 1, "Otro informe")),
    ])  # fmt: skip
    assert summary(listed) == [
        (1, "openalex-1", None, None), (2, "openalex-2", "same_title_year", 1), (3, "worldbank-1", None, None),
    ]  # fmt: skip


def test_distinct_world_bank_documents_with_the_same_title_are_all_kept_and_marked():
    """Caso real de la tarea 5: planes de compras sucesivos de un proyecto, mismo título y año."""
    title = "Colombia - Access and Quality in Higher Education Project - Procurement Plan"
    listed = label_duplicates([page("worldbank",
        r("worldbank", 1, title, year=2019, sid="D1", url="https://wb.example/1"),
        r("worldbank", 2, title, year=2019, sid="D2", url="https://wb.example/2"),
        r("worldbank", 3, title, year=2019, sid="D3", url="https://wb.example/3"),
    )])  # fmt: skip
    assert summary(listed) == [(1, "D1", None, None), (2, "D2", "same_title_year", 1), (3, "D3", "same_title_year", 1)]
    assert [x.result.url for x in listed] == ["https://wb.example/1", "https://wb.example/2", "https://wb.example/3"]


def test_a_title_that_only_changes_articles_or_prepositions_is_almost_the_same():
    listed = label_duplicates([page("openalex",
        r("openalex", 1, "Calidad de la educación superior en Colombia", year=2012),
        r("openalex", 2, "La calidad de la educación superior en Colombia", year=2012),
    )])  # fmt: skip
    assert summary(listed)[1] == (2, "openalex-2", "similar_title", 1)


def test_a_title_without_its_subtitle_is_marked():
    listed = label_duplicates([
        page("worldbank", r("worldbank", 1, "La calidad de la educación básica en Colombia: un análisis y algunas opciones", year=2008)),
        page("openalex", r("openalex", 1, "La calidad de la educación básica en Colombia", year=2008)),
    ])  # fmt: skip
    assert summary(listed)[1] == (2, "openalex-1", "title_prefix", 1)


def test_titles_that_change_a_content_word_are_different_works():
    """Medido: letra a letra se parecen un 91–93 %, pero son trabajos distintos."""
    pairs = [
        ("Calidad de la educación básica primaria en Colombia", "Calidad de la educación básica y media en Colombia"),
        ("The Effect of Quality of Education on Crime: Evidence from Colombia",
         "The Effect of Quality of Education on Violence: Evidence from Colombia"),
        ("Calidad de la educación primaria en Colombia", "Calidad de la educación secundaria en Colombia"),
    ]  # fmt: skip
    for a, b in pairs:
        listed = label_duplicates([page("openalex", r("openalex", 1, a, year=2012), r("openalex", 2, b, year=2012))])
        assert [x.duplicate for x in listed] == [None, None], (a, b)


def test_a_short_title_is_not_the_beginning_of_a_longer_one():
    """«Calidad de la educación» está al comienzo de muchos títulos: menos de 4 palabras con contenido no cuenta."""
    listed = label_duplicates([page("openalex",
        r("openalex", 1, "Calidad de la educación", year=2012),
        r("openalex", 2, "Calidad de la educación: el caso de Bogotá", year=2012),
    )])  # fmt: skip
    assert [x.duplicate for x in listed] == [None, None]


def test_the_same_title_in_another_year_is_not_marked():
    listed = label_duplicates([page("openalex", r("openalex", 1, "Informe anual", year=2001), r("openalex", 2, "Informe anual", year=2002))])
    assert [x.duplicate for x in listed] == [None, None]


def test_a_short_title_without_year_is_not_marked():
    listed = label_duplicates([page("openalex", r("openalex", 1, "Educación", year=None), r("openalex", 2, "Educación", year=None))])
    assert [x.duplicate for x in listed] == [None, None]


def test_a_long_title_without_year_is_marked_as_same_title():
    title = "Calidad de la educación básica y media en Colombia: diagnóstico"
    listed = label_duplicates([page("openalex", r("openalex", 1, title, year=2012), r("openalex", 2, title, year=None))])
    assert summary(listed)[1] == (2, "openalex-2", "same_title", 1)


def test_the_same_title_with_different_dois_may_be_another_version():
    listed = label_duplicates([page("openalex",
        r("openalex", 1, "Editorial sobre calidad educativa en Colombia", doi="10.1234/a"),
        r("openalex", 2, "Editorial sobre calidad educativa en Colombia", doi="10.1234/b"),
    )])  # fmt: skip
    assert summary(listed)[1] == (2, "openalex-2", "other_version", 1)


def test_different_dois_and_different_titles_are_not_marked():
    listed = label_duplicates([page("openalex", r("openalex", 1, "Uno", doi="10.1234/a"), r("openalex", 2, "Dos", doi="10.1234/b"))])
    assert [x.duplicate for x in listed] == [None, None]


def test_the_strongest_reason_wins():
    """Se parece al 1 por el título y al 2 por el DOI: gana el DOI."""
    listed = label_duplicates([
        page("openalex", r("openalex", 1, "La calidad de la educación superior en Colombia", year=2012)),
        page("worldbank", r("worldbank", 1, "Otro informe del banco", doi="10.1234/z")),
        page("other", r("other", 1, "Calidad de la educación superior en Colombia", year=2012, doi="10.1234/z")),
    ])  # fmt: skip
    assert summary(listed)[-1] == (3, "other-1", "same_doi", 2)


def test_untitled_results_are_kept_and_not_marked():
    listed = label_duplicates([page("openalex", r("openalex", 1, None, year=None), r("openalex", 2, None, year=None))])
    assert [x.duplicate for x in listed] == [None, None]


def test_every_record_is_kept():
    pages = [
        page("openalex", *(r("openalex", i, "Mismo título largo de un trabajo", year=2001) for i in range(1, 6))),
        page("worldbank", *(r("worldbank", i, "Mismo título largo de un trabajo", year=2001) for i in range(1, 4))),
    ]  # fmt: skip
    listed = label_duplicates(pages)
    assert len(listed) == 8
    assert [x.number for x in listed] == list(range(1, 9))
    assert sum(x.duplicate is None for x in listed) == 1


def test_labels_say_why_in_spanish():
    listed = label_duplicates([page("openalex",
        r("openalex", 1, "Calidad de la educación superior en Colombia", year=2012),
        r("openalex", 2, "La calidad de la educación superior en Colombia", year=2012),
    )])  # fmt: skip
    assert duplicate_label(listed[1].duplicate) == "título casi igual (solo cambian artículos o preposiciones)"
