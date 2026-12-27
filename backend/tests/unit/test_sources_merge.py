"""Unión de resultados de varias fuentes (CLAUDE.md §17, tarea 3): sin duplicados, alternando fuentes."""

from api.sources.merge import merge, normalize_title
from api.sources.model import Access, SourcePage, SourceResult


def r(source, rank, title, year=2001, doi=None, access=Access.NO_KNOWN_FREE_COPY, url=None, free_url=None, sid=None):
    return SourceResult(
        source=source, source_id=sid or f"{source}-{rank}", rank=rank, title=title, authors=("A",), more_authors=0,
        year=year, venue=None, doc_type=None, language=None, doi=doi, access=access, url=url, free_url=free_url,
    )  # fmt: skip


def page(source, *results):
    return SourcePage(source, len(results), tuple(results))


def test_titles_are_compared_without_case_accents_or_punctuation():
    assert normalize_title("Calidad de la Educación: ¿un problema?") == normalize_title("calidad de la educacion un problema")


def test_sources_alternate_each_in_its_own_order():
    merged = merge([
        page("openalex", r("openalex", 1, "Uno A"), r("openalex", 2, "Dos A"), r("openalex", 3, "Tres A")),
        page("worldbank", r("worldbank", 1, "Uno B")),
    ])  # fmt: skip
    assert [m.title for m in merged] == ["Uno A", "Uno B", "Dos A", "Tres A"]


def test_the_same_doi_is_one_result_found_in_both_sources():
    merged = merge([
        page("openalex", r("openalex", 1, "Título en OpenAlex", doi="10.1/x")),
        page("worldbank", r("worldbank", 1, "Otro título", doi="10.1/x")),
    ])  # fmt: skip
    [m] = merged
    assert [f.source for f in m.found_in] == ["openalex", "worldbank"]
    assert m.title == "Título en OpenAlex"


def test_the_same_title_and_year_without_doi_is_one_result():
    """Caso real de la tarea 1: OpenAlex trae dos registros del mismo trabajo, sin DOI."""
    merged = merge([page("openalex",
        r("openalex", 1, "Determinantes de la calidad de la educación", free_url="https://r.example/a.pdf",
          access=Access.LEGAL_FREE_COPY),
        r("openalex", 2, "Determinantes de la Calidad de la Educación", url="https://ideas.example/x"),
    )])  # fmt: skip
    [m] = merged
    assert len(m.found_in) == 2
    assert m.access is Access.LEGAL_FREE_COPY
    assert m.free_url == "https://r.example/a.pdf"
    assert m.url == "https://ideas.example/x"  # el primero no tenía página: se toma la del otro


def test_a_doi_and_a_title_link_the_same_work():
    merged = merge([
        page("openalex", r("openalex", 1, "Un trabajo con título bastante largo", doi="10.1/y")),
        page("worldbank", r("worldbank", 1, "Un trabajo con título bastante largo")),
    ])  # fmt: skip
    assert len(merged) == 1


def test_same_title_different_year_are_different_works():
    merged = merge([page("openalex", r("openalex", 1, "Informe anual", year=2001), r("openalex", 2, "Informe anual", year=2002))])
    assert len(merged) == 2


def test_a_short_title_without_year_is_never_merged_by_title():
    merged = merge([page("openalex", r("openalex", 1, "Educación", year=None), r("openalex", 2, "Educación", year=None))])
    assert len(merged) == 2


def test_different_dois_are_different_works_even_with_the_same_title():
    merged = merge([page("openalex", r("openalex", 1, "Editorial", doi="10.1/a"), r("openalex", 2, "Editorial", doi="10.1/b"))])
    assert len(merged) == 2


def test_the_best_access_wins_but_paid_never_hides_a_free_copy():
    merged = merge([
        page("openalex", r("openalex", 1, "Mismo", doi="10.1/z", access=Access.PAID)),
        page("worldbank", r("worldbank", 1, "Mismo", doi="10.1/z", access=Access.FREE, free_url="https://wb.example/a.pdf")),
    ])  # fmt: skip
    [m] = merged
    assert m.access is Access.FREE
    assert m.free_url == "https://wb.example/a.pdf"


def test_an_untitled_result_is_kept():
    merged = merge([page("openalex", r("openalex", 1, None, year=None), r("openalex", 2, None, year=None))])
    assert len(merged) == 2


def test_distinct_world_bank_documents_with_the_same_title_and_year_stay_apart():
    """Caso real de la tarea 5: planes de compras sucesivos de un proyecto, mismo título y año, documentos distintos."""
    title = "Colombia - Access and Quality in Higher Education Project - Procurement Plan"
    merged = merge([page("worldbank",
        r("worldbank", 1, title, year=2019, sid="D1", url="https://wb.example/1"),
        r("worldbank", 2, title, year=2019, sid="D2", url="https://wb.example/2"),
        r("worldbank", 3, title, year=2019, sid="D3", url="https://wb.example/3"),
    )])  # fmt: skip
    assert [m.url for m in merged] == ["https://wb.example/1", "https://wb.example/2", "https://wb.example/3"]
    assert all(len(m.found_in) == 1 for m in merged)


def test_the_same_world_bank_record_twice_is_still_one_result():
    merged = merge([page("worldbank", r("worldbank", 1, "Un informe", sid="D1"), r("worldbank", 2, "Un informe", sid="D1"))])
    assert len(merged) == 1


def test_a_world_bank_document_still_joins_its_openalex_twin_by_title():
    """Otra fuente con el mismo título y año sigue uniéndose, aunque haya varios documentos del Banco Mundial."""
    title = "The Quality of Education in Colombia: An Analysis and Options for a Policy Agenda"
    merged = merge([
        page("openalex", r("openalex", 1, title, year=2008, sid="W1")),
        page("worldbank", r("worldbank", 1, title, year=2008, sid="D1"), r("worldbank", 2, title, year=2008, sid="D2")),
    ])  # fmt: skip
    assert [[f.source_id for f in m.found_in] for m in merged] == [["W1", "D1"], ["D2"]]


def test_openalex_records_with_the_same_title_and_year_are_still_duplicates():
    """En OpenAlex, dos registros con el mismo título y año son el mismo trabajo indexado dos veces (visto en la tarea 5)."""
    merged = merge([page("openalex",
        r("openalex", 1, "Calidad de la educación básica y media en Colombia", year=2012, sid="W1"),
        r("openalex", 2, "Calidad de la educación básica y media en Colombia", year=2012, sid="W2"),
    )])  # fmt: skip
    assert len(merged) == 1
