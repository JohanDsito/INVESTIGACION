"""Cliente de LA Referencia (CLAUDE.md §18, tarea 1).

Sin red: respuestas inventadas con la forma de las reales (tarea 0, VuFind 11): ``resultCount``,
``status`` y ``records``; cada registro trae campos con nombre (``title``, ``primaryAuthors``…) y
``rawData`` con el acceso (``eu_rights_str_mv``), el país de la red y los identificadores.
"""

import json
from urllib.parse import parse_qs, urlsplit

import pytest

from api.sources import lareferencia
from api.sources.http import FetchError
from api.sources.model import Access, SourceBlocked, SourceError


def record(id_="CO_0123abcd", rights=("openAccess",), **over):
    raw = {
        "id": id_,
        "network_name_str": "Colombia",
        "eu_rights_str_mv": list(rights) if rights is not None else None,
        "identifier_str_mv": ["Pérez, A. (2018). Un libro inventado. Bogotá", "978-958-0-00000-0", "https://doi.org/10.5555/INV.1"],
        "author": ["Pérez, Ana"],
    }
    base = {
        "id": id_,
        "title": "Un libro inventado sobre calidad de la educación",
        "primaryAuthors": ["Pérez, Ana", "Gómez, Luis"],
        "secondaryAuthors": ["Director, Uno"],
        "publicationDates": ["2018"],
        "institutions": ["Universidad Inventada"],
        "formats": ["book"],
        "languages": ["spa"],
        "urls": [{"url": "http://hdl.handle.net/1/1", "desc": "http://hdl.handle.net/1/1"}],
        "rawData": {k: v for k, v in raw.items() if v is not None},
    }
    base.update(over)
    return {k: v for k, v in base.items() if v is not None}


def response(*records, total=None, status="OK"):
    return json.dumps({"resultCount": len(records) if total is None else total, "records": list(records),
                       "status": status}).encode()  # fmt: skip


class FakeFetch:
    def __init__(self, body=b"", error=None):
        self.body, self.error, self.calls = body, error, []

    def __call__(self, url, headers, timeout):
        self.calls.append((url, dict(headers), timeout))
        if self.error:
            raise self.error
        return self.body


def one(rec):
    [r] = lareferencia.search("x", fetch=FakeFetch(response(rec)), limit=20, timeout=10).results
    return r


# --- La consulta ---------------------------------------------------------------------------------


def test_one_request_with_the_query_as_written_and_the_fields_needed():
    fetch = FakeFetch(response())
    lareferencia.search("calidad de la educación \"Colombia\"", fetch=fetch, limit=25, timeout=7)
    [(url, headers, timeout)] = fetch.calls
    parts = urlsplit(url)
    assert (parts.scheme, parts.netloc, parts.path) == ("https", "buscador.lareferencia.info", "/api/v1/search")
    query = parse_qs(parts.query)
    assert query["lookfor"] == ['calidad de la educación "Colombia"']
    assert query["limit"] == ["25"]
    assert query["page"] == ["1"]
    assert {"id", "title", "primaryAuthors", "publicationDates", "institutions", "urls", "rawData"} <= set(query["field[]"])
    assert headers == {}
    assert timeout == 7


@pytest.mark.parametrize("text", ["", "   "])
def test_an_empty_query_is_refused(text):
    with pytest.raises(ValueError):
        lareferencia.search(text, fetch=FakeFetch(), limit=20, timeout=10)


@pytest.mark.parametrize("limit", [0, 101])
def test_the_limit_is_checked(limit):
    with pytest.raises(ValueError):
        lareferencia.search("x", fetch=FakeFetch(), limit=limit, timeout=10)


# --- La respuesta --------------------------------------------------------------------------------


def test_a_record_is_read_into_the_common_format():
    page = lareferencia.search("x", fetch=FakeFetch(response(record(), total=7299)), limit=20, timeout=10)
    assert (page.source, page.total) == ("lareferencia", 7299)
    [r] = page.results
    assert r.source == "lareferencia"
    assert r.source_id == "CO_0123abcd"
    assert r.rank == 1
    assert r.title == "Un libro inventado sobre calidad de la educación"
    assert r.authors == ("Pérez, Ana", "Gómez, Luis")  # sin directores ni otros secundarios
    assert r.year == 2018
    assert r.venue == "Universidad Inventada (Colombia)"
    assert r.doc_type == "book"
    assert r.language == "es"
    assert r.doi == "10.5555/inv.1"
    assert r.url == "https://buscador.lareferencia.info/Record/CO_0123abcd"
    assert r.doc_group is None
    assert r.publisher_url is None


def test_open_access_is_a_legal_free_copy_in_the_repository():
    r = one(record())
    assert r.access is Access.LEGAL_FREE_COPY
    assert r.free_url == "http://hdl.handle.net/1/1"
    assert r.other_copies == ()


def test_more_repository_links_are_other_copies():
    links = [{"url": "http://hdl.handle.net/1/1"}, {"url": "https://repo.example.edu/a.pdf"},
             {"url": "http://hdl.handle.net/1/1"}, {"url": "javascript:alert(1)"}]  # fmt: skip
    r = one(record(urls=links))
    assert r.free_url == "http://hdl.handle.net/1/1"
    assert [(c.url, c.host) for c in r.other_copies] == [("https://repo.example.edu/a.pdf", "repo.example.edu")]


@pytest.mark.parametrize(
    "rights", [("embargoedAccess",), ("restrictedAccess",), ("closedAccess",), ("embargoedAccess", "closedAccess")]
)
def test_embargoed_restricted_or_closed_has_no_known_free_copy(rights):
    r = one(record(rights=rights))
    assert r.access is Access.NO_KNOWN_FREE_COPY
    assert r.free_url is None
    assert r.other_copies == ()


@pytest.mark.parametrize("rights", [None, (), ("otroValor",), ("openAccess", "embargoedAccess")])
def test_missing_unknown_or_contradictory_rights_are_not_stated(rights):
    """R2: sin dato, con un valor que no se conoce o con dos que se contradicen, no se afirma nada."""
    r = one(record(rights=rights))
    assert r.access is Access.NOT_STATED
    assert r.free_url is None
    assert r.other_copies == ()


def test_doi_links_are_not_copies_and_give_the_doi_when_the_identifiers_do_not():
    """Un enlace a doi.org ya sale como DOI, y no es necesariamente una copia abierta."""
    links = [{"url": "http://hdl.handle.net/1/1"}, {"url": "https://doi.org/10.7777/X.2"}]
    r = one(record(urls=links))
    assert r.free_url == "http://hdl.handle.net/1/1"
    assert r.other_copies == ()
    assert r.doi == "10.5555/inv.1"  # el de los identificadores manda
    rec = record(urls=links)
    rec["rawData"]["identifier_str_mv"] = []
    assert one(rec).doi == "10.7777/x.2"
    rec = record(rights=("closedAccess",), urls=links)
    rec["rawData"]["identifier_str_mv"] = []
    assert one(rec).doi == "10.7777/x.2"  # el DOI se da aunque no haya copia abierta
    assert one(record(urls=[{"url": "https://doi.org/10.7777/X.2"}])).free_url is None


def test_open_access_without_a_web_link_has_no_free_url_but_keeps_the_label():
    r = one(record(urls=[{"url": "ftp://x.example/a"}]))
    assert r.access is Access.LEGAL_FREE_COPY
    assert r.free_url is None


def test_the_authors_fall_back_to_the_raw_data_and_are_capped():
    assert one(record(primaryAuthors=[])).authors == ("Pérez, Ana",)
    r = one(record(primaryAuthors=[f"Autor {i}" for i in range(12)]))
    assert (len(r.authors), r.more_authors) == (10, 2)


@pytest.mark.parametrize(
    "dates, year", [(["2018"], 2018), (["2018-05-01"], 2018), (["c2019"], 2019), (["s. f."], None), ([], None), (None, None)]
)
def test_the_year_is_the_first_four_digits(dates, year):
    assert one(record(publicationDates=dates)).year == year


@pytest.mark.parametrize("code, name", [("spa", "es"), ("eng", "en"), ("por", "pt"), ("fre", "fr"), ("fra", "fr"), ("ita", "ita")])
def test_language_codes_are_given_as_two_letters_when_known(code, name):
    assert one(record(languages=[code])).language == name


def test_the_venue_without_country_or_institution():
    rec = record(institutions=[])
    rec["rawData"].pop("network_name_str")
    r = one(rec)
    assert r.venue is None
    assert one(record(institutions=["Universidad Inventada"], rawData={"id": "x"})).venue == "Universidad Inventada"


def test_the_doi_is_found_in_the_identifiers_in_any_usual_form():
    rec = record()
    rec["rawData"]["identifier_str_mv"] = ["10.1234/ABC"]
    assert one(rec).doi == "10.1234/abc"
    rec["rawData"]["identifier_str_mv"] = ["texto sin doi", "isbn 978-1"]
    assert one(rec).doi is None


def test_the_record_id_is_escaped_in_the_link():
    assert one(record(id_="CO_a/../b?c")).url == "https://buscador.lareferencia.info/Record/CO_a%2F..%2Fb%3Fc"
    assert one(record(id_="")).url is None


def test_ranks_follow_the_order_of_la_referencia_and_the_limit_is_respected():
    page = lareferencia.search("x", fetch=FakeFetch(response(*[record(f"CO_{i}") for i in range(5)])), limit=2, timeout=10)
    assert [(r.rank, r.source_id) for r in page.results] == [(1, "CO_0"), (2, "CO_1")]


def test_no_results_come_without_records():
    page = lareferencia.search("x", fetch=FakeFetch(json.dumps({"resultCount": 0, "status": "OK"}).encode()), limit=20, timeout=10)
    assert (page.total, page.results) == (0, ())


# --- Bloqueo y errores ---------------------------------------------------------------------------


@pytest.mark.parametrize("status", [403, 429])
def test_a_refusal_is_reported_as_blocked_without_retrying(status):
    """§18: si LA Referencia rechaza al programa, no se esquiva ni se reintenta."""
    fetch = FakeFetch(error=FetchError("http", status, b"<html>"))
    with pytest.raises(SourceBlocked, match="no se intenta esquivar"):
        lareferencia.search("x", fetch=fetch, limit=20, timeout=10)
    assert len(fetch.calls) == 1


@pytest.mark.parametrize("body", [b"<!DOCTYPE html><html>Verificando que no eres un robot</html>", b"  <html><body>", b"\n<HTML>"])
def test_a_web_page_instead_of_data_is_treated_as_a_bot_check(body):
    with pytest.raises(SourceBlocked):
        lareferencia.search("x", fetch=FakeFetch(body), limit=20, timeout=10)


@pytest.mark.parametrize(
    "error, message",
    [
        (FetchError("timeout"), "LA Referencia no respondió a tiempo."),
        (FetchError("network"), "No se pudo conectar con LA Referencia."),
        (FetchError("http", 500), "LA Referencia respondió con un error (HTTP 500)."),
    ],
)
def test_other_fetch_errors_are_normal_errors(error, message):
    fetch = FakeFetch(error=error)
    with pytest.raises(SourceError, match=message.replace("(", r"\(").replace(")", r"\)")) as info:
        lareferencia.search("x", fetch=fetch, limit=20, timeout=10)
    assert not isinstance(info.value, SourceBlocked)
    assert len(fetch.calls) == 1


@pytest.mark.parametrize(
    "body", [b"no es json", b"[]", b'{"status": "ERROR", "statusMessage": "x"}', b'{"status": "OK", "records": 3}']
)
def test_an_answer_that_cannot_be_read_is_an_error(body):
    with pytest.raises(SourceError, match="LA Referencia devolvió una respuesta que no se entiende.") as info:
        lareferencia.search("x", fetch=FakeFetch(body), limit=20, timeout=10)
    assert not isinstance(info.value, SourceBlocked)


def test_the_manual_search_link_carries_the_query():
    url = lareferencia.manual_search_url("calidad de la educación")
    parts = urlsplit(url)
    assert (parts.scheme, parts.netloc, parts.path) == ("https", "buscador.lareferencia.info", "/Search/Results")
    assert parse_qs(parts.query)["lookfor"] == ["calidad de la educación"]
