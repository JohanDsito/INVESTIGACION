"""Resultados de las dos versiones de la búsqueda (CLAUDE.md §19, tarea 3). Sin red."""

from api.sources.bilingual import merge_languages
from api.sources.duplicates import label_duplicates
from api.sources.model import Access, SourcePage, SourceResult
from api.sources.translate import GlossaryEntry, translate

SOURCES = ("openalex", "worldbank")


def r(source, sid, title="Un título", doi=None):
    return SourceResult(
        source=source, source_id=sid, rank=1, title=title, authors=("A",), more_authors=0, year=2001,
        venue=None, doc_type=None, language=None, doi=doi, access=Access.FREE, url=None, free_url=None,
    )  # fmt: skip


def page(source, total, *results):
    return SourcePage(source, total, tuple(results))


def ids(pages):
    return [(p.source, [x.source_id for x in p.results]) for p in pages]


def test_languages_alternate_inside_each_source():
    pages, found = merge_languages(
        {
            "es": [page("openalex", 361, r("openalex", "E1"), r("openalex", "E2"), r("openalex", "E3"))],
            "en": [page("openalex", 264_000, r("openalex", "I1"), r("openalex", "I2"))],
        },
        sources=SOURCES,
    )
    assert ids(pages) == [("openalex", ["E1", "I1", "E2", "I2", "E3"])]
    assert found[("openalex", "E1")] == ("es",) and found[("openalex", "I2")] == ("en",)
    assert pages[0].total == 361  # el de la versión en español


def test_the_same_record_in_both_languages_is_shown_once():
    pages, found = merge_languages(
        {
            "es": [page("openalex", 2, r("openalex", "W1"), r("openalex", "W2"))],
            "en": [page("openalex", 2, r("openalex", "W2"), r("openalex", "W9"))],
        },
        sources=SOURCES,
    )
    assert ids(pages) == [("openalex", ["W1", "W2", "W9"])]
    assert found[("openalex", "W2")] == ("es", "en")


def test_order_of_languages_in_found_with_is_always_spanish_first():
    _, found = merge_languages(
        {"es": [page("openalex", 2, r("openalex", "X"), r("openalex", "W"))],
         "en": [page("openalex", 1, r("openalex", "W"))]},  # fmt: skip
        sources=SOURCES,
    )
    assert found[("openalex", "W")] == ("es", "en")


def test_same_id_in_different_sources_is_not_the_same_record():
    pages, found = merge_languages(
        {"es": [page("openalex", 1, r("openalex", "1"))], "en": [page("worldbank", 1, r("worldbank", "1"))]},
        sources=SOURCES,
    )
    assert ids(pages) == [("openalex", ["1"]), ("worldbank", ["1"])]
    assert found[("openalex", "1")] == ("es",) and found[("worldbank", "1")] == ("en",)


def test_nothing_is_removed_inside_one_language():
    pages, _ = merge_languages({"es": [page("openalex", 2, r("openalex", "W1"), r("openalex", "W1"))]}, sources=SOURCES)
    assert ids(pages) == [("openalex", ["W1", "W1"])]


def test_a_source_that_answered_only_in_english_keeps_its_total():
    pages, _ = merge_languages({"es": [], "en": [page("worldbank", 882, r("worldbank", "1"))]}, sources=SOURCES)
    assert [(p.source, p.total) for p in pages] == [("worldbank", 882)]


def test_sources_keep_their_order_and_duplicates_are_still_marked():
    pages, _ = merge_languages(
        {
            "es": [page("worldbank", 1, r("worldbank", "11", "Informe de calidad", doi="10.1/x")),
                   page("openalex", 1, r("openalex", "W1", "Otro"))],
            "en": [page("openalex", 1, r("openalex", "W5", "Quality report", doi="10.1/x"))],
        },
        sources=SOURCES,
    )  # fmt: skip
    assert [p.source for p in pages] == ["openalex", "worldbank"]
    listed = label_duplicates(pages)
    marked = [(x.result.source_id, x.duplicate.reason if x.duplicate else None) for x in listed]
    assert ("W5", "same_doi") in marked  # mismo DOI en dos idiomas: sí se marca


# --- ¿Se busca en inglés? ----------------------------------------------------------------------

GLOSSARY = [GlossaryEntry(1, "Colombia", "Colombia", "proposed"), GlossaryEntry(2, "docente", "teacher", "proposed"),
            GlossaryEntry(3, "calidad", "quality", "proposed")]  # fmt: skip


def test_translates_something_only_when_a_positive_term_changes():
    assert translate("calidad Colombia", GLOSSARY).translates_something
    assert not translate("Colombia gestión", GLOSSARY).translates_something
    assert not translate("Colombia -docente", GLOSSARY).translates_something  # solo cambió una exclusión
    assert not translate("Colombia ICFES", GLOSSARY).translates_something
