"""Cliente de ERIC (CLAUDE.md §18, tarea 1).

Sin red: respuestas inventadas con la forma de las reales (tarea 0): ``response.numFound`` y
``response.docs``; ``author``, ``publicationtype`` y ``language`` son listas; ``e_fulltextauth`` es 0 o 1.
"""

import json
from urllib.parse import parse_qs, urlsplit

import pytest

from api.sources import eric
from api.sources.http import FetchError
from api.sources.model import Access, SourceError


def doc(id_="EJ123456", **over):
    base = {
        "id": id_,
        "title": "Un artículo inventado sobre calidad educativa en Colombia",
        "author": ["Pérez, Ana", "Gómez, Luis"],
        "publicationdateyear": 1993,
        "publicationtype": ["Reports - Research", "Journal Articles"],
        "source": "Revista Inventada",
        "publisher": "Editorial Inventada",
        "language": ["English"],
        "url": "http://dx.doi.org/10.1234/ABC.5",
        "e_fulltextauth": 0,
    }
    base.update(over)
    return {k: v for k, v in base.items() if v is not None}


def response(*docs, total=None):
    return json.dumps({"response": {"numFound": len(docs) if total is None else total, "start": 0,
                                    "numFoundExact": True, "docs": list(docs)}}).encode()  # fmt: skip


class FakeFetch:
    def __init__(self, body=b"", error=None):
        self.body, self.error, self.calls = body, error, []

    def __call__(self, url, headers, timeout):
        self.calls.append((url, dict(headers), timeout))
        if self.error:
            raise self.error
        return self.body


def sent_query(text):
    fetch = FakeFetch(response())
    eric.search(text, fetch=fetch, limit=20, timeout=10)
    [(url, _, _)] = fetch.calls
    return parse_qs(urlsplit(url).query)["search"][0]


# --- La consulta ---------------------------------------------------------------------------------


def test_the_request_goes_to_the_eric_api_with_limit_and_fields():
    fetch = FakeFetch(response())
    eric.search("education quality", fetch=fetch, limit=25, timeout=7)
    [(url, headers, timeout)] = fetch.calls
    parts = urlsplit(url)
    assert (parts.scheme, parts.netloc, parts.path) == ("https", "api.ies.ed.gov", "/eric/")
    query = parse_qs(parts.query)
    assert query["format"] == ["json"]
    assert query["rows"] == ["25"]
    assert query["start"] == ["0"]
    assert set(query["fields"][0].split(",")) >= {"id", "title", "author", "e_fulltextauth", "url"}
    assert headers == {}
    assert timeout == 7


def test_words_go_in_and_because_eric_uses_or_by_default():
    """Por defecto ERIC une las palabras con O (sus preguntas frecuentes; tarea 0)."""
    assert sent_query("education quality Colombia") == "education AND quality AND Colombia"


def test_phrases_keep_their_straight_quotes_and_curly_or_latin_quotes_are_converted():
    assert sent_query('"educational quality" Colombia') == '"educational quality" AND Colombia'
    assert sent_query("“educational quality” Colombia") == '"educational quality" AND Colombia'
    assert sent_query("«educational quality» Colombia") == '"educational quality" AND Colombia'


def test_an_unclosed_quote_becomes_a_phrase_up_to_the_end():
    assert sent_query('Colombia "educational quality') == 'Colombia AND "educational quality"'


def test_a_minus_sign_before_a_word_or_phrase_excludes_it():
    assert sent_query("education quality -higher") == "education AND quality AND NOT higher"
    assert sent_query('education -"higher education"') == 'education AND NOT "higher education"'


def test_solr_special_characters_are_removed_but_hyphens_and_apostrophes_inside_words_stay():
    """Un paréntesis sin cerrar rompe la consulta de ERIC (comprobado): se quitan los signos de Solr."""
    assert sent_query("Colombia AND (a") == "Colombia AND a"
    assert sent_query("title:Colombia quality*") == "title AND Colombia AND quality"
    assert sent_query("socio-economic children's Colombia") == "socio-economic AND children's AND Colombia"
    assert sent_query("{quality} [Colombia] ^2 ~ ! \\ /") == "quality AND Colombia AND 2"


def test_operators_written_in_capitals_are_read_as_the_system_reads_them():
    """Todo va en Y: «AND» y «OR» escritos se quitan (la búsqueda es de todas las palabras) y «NOT»
    excluye lo que sigue, como el menos. En minúsculas son palabras."""
    assert sent_query("education OR quality NOT Colombia") == "education AND quality AND NOT Colombia"
    assert sent_query("education and quality") == "education AND and AND quality"


@pytest.mark.parametrize("text", ["((( ***", "AND OR", "NOT", "-", '""', "-higher", '-"higher education"'])
def test_a_query_with_nothing_searchable_returns_no_results_without_asking(text):
    fetch = FakeFetch(response())
    page = eric.search(text, fetch=fetch, limit=20, timeout=10)
    assert fetch.calls == []
    assert (page.source, page.total, page.results) == ("eric", 0, ())


@pytest.mark.parametrize("text", ["", "   "])
def test_an_empty_query_is_refused(text):
    with pytest.raises(ValueError):
        eric.search(text, fetch=FakeFetch(), limit=20, timeout=10)


@pytest.mark.parametrize("limit", [0, 101])
def test_the_limit_is_checked(limit):
    with pytest.raises(ValueError):
        eric.search("x", fetch=FakeFetch(), limit=limit, timeout=10)


# --- La respuesta --------------------------------------------------------------------------------


def test_a_record_is_read_into_the_common_format():
    page = eric.search("x", fetch=FakeFetch(response(doc(), total=62)), limit=20, timeout=10)
    assert (page.source, page.total) == ("eric", 62)
    [r] = page.results
    assert r.source == "eric"
    assert r.source_id == "EJ123456"
    assert r.rank == 1
    assert r.title == "Un artículo inventado sobre calidad educativa en Colombia"
    assert r.authors == ("Pérez, Ana", "Gómez, Luis")
    assert r.more_authors == 0
    assert r.year == 1993
    assert r.venue == "Revista Inventada"
    assert r.doc_type == "Journal Articles; Reports - Research"  # ordenados: ERIC los da en orden variable
    assert r.language == "English"
    assert r.url == "https://eric.ed.gov/?id=EJ123456"
    assert r.doc_group is None
    assert r.other_copies == ()


def test_with_full_text_in_eric_the_access_is_free_with_the_eric_pdf():
    """``e_fulltextauth = 1``: el PDF de files.eric.ed.gov abre (comprobado en la tarea 0)."""
    [r] = eric.search("x", fetch=FakeFetch(response(doc("ED500001", e_fulltextauth=1))), limit=20, timeout=10).results
    assert r.access is Access.FREE
    assert r.free_url == "https://files.eric.ed.gov/fulltext/ED500001.pdf"


@pytest.mark.parametrize("value", [0, None, "1", True, 2])
def test_without_full_text_in_eric_the_access_is_not_stated(value):
    """«No» quiere decir que ERIC no tiene la copia, no que el documento sea de pago (R2)."""
    [r] = eric.search("x", fetch=FakeFetch(response(doc(e_fulltextauth=value))), limit=20, timeout=10).results
    assert r.access is Access.NOT_STATED
    assert r.free_url is None


def test_a_doi_link_gives_the_doi_and_no_separate_publisher_link():
    [r] = eric.search("x", fetch=FakeFetch(response(doc())), limit=20, timeout=10).results
    assert r.doi == "10.1234/abc.5"
    assert r.publisher_url is None


def test_another_link_is_kept_as_the_publisher_link():
    d = doc(url="https://www.editorial.example/libro/1")
    [r] = eric.search("x", fetch=FakeFetch(response(d)), limit=20, timeout=10).results
    assert r.doi is None
    assert r.publisher_url == "https://www.editorial.example/libro/1"


@pytest.mark.parametrize("url", [None, "javascript:alert(1)", "ftp://x.example/a", "no es un enlace"])
def test_a_missing_or_non_web_link_is_left_out(url):
    [r] = eric.search("x", fetch=FakeFetch(response(doc(url=url))), limit=20, timeout=10).results
    assert (r.doi, r.publisher_url) == (None, None)


@pytest.mark.parametrize("id_", ["XX123", "EJ12a", "ED1/../x", "", None])
def test_links_are_only_built_from_valid_eric_ids(id_):
    d = doc(id_, e_fulltextauth=1)
    [r] = eric.search("x", fetch=FakeFetch(response(d)), limit=20, timeout=10).results
    assert (r.url, r.free_url) == (None, None)
    assert r.access is Access.NOT_STATED


def test_the_venue_falls_back_to_the_publisher():
    [r] = eric.search("x", fetch=FakeFetch(response(doc(source=None))), limit=20, timeout=10).results
    assert r.venue == "Editorial Inventada"


def test_more_than_ten_authors_are_counted_but_not_listed():
    d = doc(author=[f"Autor {i}" for i in range(13)])
    [r] = eric.search("x", fetch=FakeFetch(response(d)), limit=20, timeout=10).results
    assert len(r.authors) == 10
    assert r.more_authors == 3


def test_odd_values_do_not_break_the_record():
    d = {"id": "ED1", "title": None, "author": "Una sola, Autora", "publicationdateyear": "1990",
         "publicationtype": None, "language": [], "e_fulltextauth": 1}  # fmt: skip
    [r] = eric.search("x", fetch=FakeFetch(response(d)), limit=20, timeout=10).results
    assert r.title is None
    assert r.authors == ("Una sola, Autora",)
    assert r.year == 1990
    assert (r.doc_type, r.language, r.venue) == (None, None, None)
    assert r.access is Access.FREE


def test_ranks_follow_the_order_of_eric_and_the_limit_is_respected():
    docs = [doc(f"EJ{i}") for i in range(1, 6)]
    page = eric.search("x", fetch=FakeFetch(response(*docs)), limit=3, timeout=10)
    assert [(r.rank, r.source_id) for r in page.results] == [(1, "EJ1"), (2, "EJ2"), (3, "EJ3")]


# --- Errores -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "error, message",
    [
        (FetchError("timeout"), "ERIC no respondió a tiempo."),
        (FetchError("network"), "No se pudo conectar con ERIC."),
        (FetchError("http", 500), "ERIC respondió con un error (HTTP 500)."),
    ],
)
def test_fetch_errors_become_messages_in_spanish(error, message):
    fetch = FakeFetch(error=error)
    with pytest.raises(SourceError, match=message.replace("(", r"\(").replace(")", r"\)")):
        eric.search("x", fetch=fetch, limit=20, timeout=10)
    assert len(fetch.calls) == 1  # sin reintentos


@pytest.mark.parametrize("body", [b"no es json", b"{}", b'{"response": {"docs": 3}}', b"[]"])
def test_an_answer_that_cannot_be_read_is_an_error(body):
    with pytest.raises(SourceError, match="ERIC devolvió una respuesta que no se entiende."):
        eric.search("x", fetch=FakeFetch(body), limit=20, timeout=10)
