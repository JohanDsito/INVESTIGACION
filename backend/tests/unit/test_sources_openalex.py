"""Cliente de OpenAlex (Fase 2, primer paso; CLAUDE.md §17, tarea 1).

Sin red: las respuestas son inventadas, con la forma de las reales (comprobada en la tarea 0).
"""

import json
from urllib.parse import parse_qs, urlsplit

import pytest

from api.sources import openalex
from api.sources.http import FetchError
from api.sources.model import ACCESS_LABELS, Access, SourceError, normalize_doi


def work(**over):
    base = {
        "id": "https://openalex.org/W1",
        "doi": "https://doi.org/10.1234/ABC.5",
        "display_name": "Calidad de la educación en un país inventado",
        "publication_year": 2001,
        "type": "article",
        "language": "es",
        "authorships": [
            {"author": {"display_name": "Ana Pérez"}},
            {"author": {"display_name": "Luis Gómez"}},
        ],
        "primary_location": {
            "landing_page_url": "https://editorial.example/articulo/5",
            "pdf_url": None,
            "source": {"display_name": "Revista Inventada de Educación"},
        },
        "open_access": {"is_oa": False, "oa_status": "closed", "oa_url": None},
        "best_oa_location": None,
        "relevance_score": 12.5,
    }
    base.update(over)
    return base


def response(*works, count=None):
    return json.dumps({"meta": {"count": len(works) if count is None else count}, "results": list(works)}).encode()


class FakeFetch:
    def __init__(self, body=b"", error=None):
        self.body, self.error, self.calls = body, error, []

    def __call__(self, url, headers, timeout):
        self.calls.append((url, dict(headers), timeout))
        if self.error:
            raise self.error
        return self.body


# --- Petición -----------------------------------------------------------------------------------


def test_the_request_searches_works_with_only_the_needed_fields():
    fetch = FakeFetch(response())
    openalex.search("calidad de la educación", fetch=fetch, api_key=None, limit=25, timeout=10)
    [(url, headers, timeout)] = fetch.calls
    parts = urlsplit(url)
    assert (parts.scheme, parts.netloc, parts.path) == ("https", "api.openalex.org", "/works")
    query = parse_qs(parts.query)
    assert query["search"] == ["calidad de la educación"]
    assert query["per_page"] == ["25"]
    assert set(query["select"][0].split(",")) >= {"id", "doi", "display_name", "open_access", "primary_location"}
    assert timeout == 10


def test_the_key_goes_in_a_header_never_in_the_url():
    fetch = FakeFetch(response())
    openalex.search("calidad", fetch=fetch, api_key="clave-secreta-123", limit=5, timeout=10)
    [(url, headers, _)] = fetch.calls
    assert "clave-secreta-123" not in url
    assert headers["Authorization"] == "Bearer clave-secreta-123"


def test_without_a_key_there_is_no_authorization_header():
    fetch = FakeFetch(response())
    openalex.search("calidad", fetch=fetch, api_key=None, limit=5, timeout=10)
    assert "Authorization" not in fetch.calls[0][1]


def test_the_limit_stays_within_what_openalex_allows():
    with pytest.raises(ValueError):
        openalex.search("calidad", fetch=FakeFetch(response()), api_key=None, limit=101, timeout=10)


# --- Resultado ----------------------------------------------------------------------------------


def test_a_work_becomes_a_common_result():
    page = openalex.search("calidad", fetch=FakeFetch(response(work(), count=361)), api_key=None, limit=5, timeout=10)
    assert page.total == 361
    [r] = page.results
    assert r.source == "openalex"
    assert r.source_id == "W1"
    assert r.title == "Calidad de la educación en un país inventado"
    assert r.authors == ("Ana Pérez", "Luis Gómez")
    assert (r.year, r.doc_type, r.language) == (2001, "article", "es")
    assert r.venue == "Revista Inventada de Educación"
    assert r.doi == "10.1234/abc.5"
    assert r.doi_url == "https://doi.org/10.1234/abc.5"
    assert r.rank == 1


def test_missing_fields_stay_empty_instead_of_failing():
    bare = {"id": "https://openalex.org/W9", "display_name": None, "authorships": None,
            "primary_location": None, "open_access": None}  # fmt: skip
    [r] = openalex.search("x", fetch=FakeFetch(response(bare)), api_key=None, limit=5, timeout=10).results
    assert (r.title, r.authors, r.year, r.venue, r.doi, r.url, r.free_url) == (None, (), None, None, None, None, None)
    assert r.access is Access.NO_KNOWN_FREE_COPY


def test_authors_are_capped_and_the_rest_counted():
    many = [{"author": {"display_name": f"Autor {i}"}} for i in range(14)]
    [r] = openalex.search("x", fetch=FakeFetch(response(work(authorships=many))), api_key=None, limit=5, timeout=10).results
    assert len(r.authors) == openalex.MAX_AUTHORS
    assert r.more_authors == 14 - openalex.MAX_AUTHORS


@pytest.mark.parametrize(
    ("status", "access"),
    [
        ("gold", Access.FREE),
        ("diamond", Access.FREE),
        ("hybrid", Access.FREE),
        ("bronze", Access.FREE),
        ("green", Access.LEGAL_FREE_COPY),
        ("closed", Access.NO_KNOWN_FREE_COPY),
    ],
)
def test_access_label_follows_the_open_access_status(status, access):
    is_oa = status != "closed"
    oa = {"is_oa": is_oa, "oa_status": status, "oa_url": "https://repositorio.example/5.pdf" if is_oa else None}
    [r] = openalex.search("x", fetch=FakeFetch(response(work(open_access=oa))), api_key=None, limit=5, timeout=10).results
    assert r.access is access


def test_closed_is_never_labelled_as_paid():
    """R2: que OpenAlex no conozca una copia abierta no prueba que haya que pagar (decisión del 27 dic.)."""
    [r] = openalex.search("x", fetch=FakeFetch(response(work())), api_key=None, limit=5, timeout=10).results
    assert r.access is not Access.PAID
    assert ACCESS_LABELS[r.access] == "Sin copia gratuita conocida"
    assert r.free_url is None
    assert r.url == "https://editorial.example/articulo/5"  # dónde conseguirlo


def test_closed_without_a_landing_page_links_to_the_doi():
    no_page = work(primary_location={"landing_page_url": None, "source": None})
    [r] = openalex.search("x", fetch=FakeFetch(response(no_page)), api_key=None, limit=5, timeout=10).results
    assert r.url == "https://doi.org/10.1234/abc.5"


def test_an_unknown_status_is_not_trusted_as_free():
    odd = work(open_access={"is_oa": True, "oa_status": "platinum", "oa_url": "https://x.example/a.pdf"})
    [r] = openalex.search("x", fetch=FakeFetch(response(odd)), api_key=None, limit=5, timeout=10).results
    assert r.access is Access.LEGAL_FREE_COPY  # hay copia gratuita, pero no se afirma que la editorial la dé


def test_green_keeps_the_free_copy_link():
    oa = {"is_oa": True, "oa_status": "green", "oa_url": "https://repositorio.example/5.pdf"}
    [r] = openalex.search("x", fetch=FakeFetch(response(work(open_access=oa))), api_key=None, limit=5, timeout=10).results
    assert r.free_url == "https://repositorio.example/5.pdf"
    assert ACCESS_LABELS[r.access] == "Versión gratuita legal"


def test_only_web_links_are_kept():
    bad = work(primary_location={"landing_page_url": "javascript:alert(1)", "source": None}, doi=None,
               open_access={"is_oa": True, "oa_status": "gold", "oa_url": "ftp://x.example/a"})  # fmt: skip
    [r] = openalex.search("x", fetch=FakeFetch(response(bad)), api_key=None, limit=5, timeout=10).results
    assert (r.url, r.free_url) == (None, None)


def test_ranks_follow_the_order_of_openalex():
    page = openalex.search("x", fetch=FakeFetch(response(work(id="https://openalex.org/W1"), work(id="https://openalex.org/W2"))),
                           api_key=None, limit=5, timeout=10)  # fmt: skip
    assert [(r.source_id, r.rank) for r in page.results] == [("W1", 1), ("W2", 2)]


@pytest.mark.parametrize(
    ("raw", "doi"),
    [
        ("https://doi.org/10.1234/ABC", "10.1234/abc"),
        ("http://dx.doi.org/10.1234/abc", "10.1234/abc"),
        ("doi:10.1234/abc", "10.1234/abc"),
        ("10.1234/abc ", "10.1234/abc"),
        ("no es un doi", None),
        ("", None),
        (None, None),
    ],
)
def test_dois_are_normalized(raw, doi):
    assert normalize_doi(raw) == doi


# --- Errores, en español ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (FetchError("timeout"), "OpenAlex no respondió a tiempo"),
        (FetchError("network"), "No se pudo conectar con OpenAlex"),
        (FetchError("http", 429, b'{"reason": "daily_budget"}'), "límite de uso de hoy"),
        (FetchError("http", 429, b'{"reason": "requests_per_second"}'), "demasiadas consultas seguidas"),
        (FetchError("http", 403, b'{"error": "key_not_activated"}'), "OpenAlex rechazó la clave"),
        (FetchError("http", 401, b""), "OpenAlex rechazó la clave"),
        (FetchError("http", 500, b"<html>"), "OpenAlex respondió con un error (HTTP 500)"),
    ],
)
def test_errors_become_spanish_messages(error, message):
    with pytest.raises(SourceError) as exc:
        openalex.search("x", fetch=FakeFetch(error=error), api_key="clave-secreta-123", limit=5, timeout=10)
    assert message in str(exc.value)
    assert "clave-secreta-123" not in str(exc.value)


def test_an_unreadable_answer_is_an_error():
    with pytest.raises(SourceError) as exc:
        openalex.search("x", fetch=FakeFetch(b"<html>no es json"), api_key=None, limit=5, timeout=10)
    assert "OpenAlex devolvió una respuesta que no se entiende" in str(exc.value)


def test_an_empty_query_is_rejected_before_asking():
    fetch = FakeFetch(response())
    with pytest.raises(ValueError):
        openalex.search("   ", fetch=fetch, api_key=None, limit=5, timeout=10)
    assert fetch.calls == []


# --- Otras copias abiertas (propuesta aprobada el 27 dic. 2026) ------------------------------------


def loc(url=None, pdf=None, is_oa=True, source=None, version=None):
    return {"is_oa": is_oa, "landing_page_url": url, "pdf_url": pdf, "version": version,
            "source": {"display_name": source} if source else None}  # fmt: skip


def open_work(locations, oa_url="https://revista.example/a.pdf"):
    return work(open_access={"is_oa": True, "oa_status": "gold", "oa_url": oa_url}, locations=locations)


def test_the_locations_are_asked_for():
    fetch = FakeFetch(response())
    openalex.search("x", fetch=fetch, api_key=None, limit=5, timeout=10)
    assert "locations" in parse_qs(urlsplit(fetch.calls[0][0]).query)["select"][0].split(",")


def test_every_other_open_copy_is_listed_with_its_site_and_version():
    w = open_work([
        loc("https://revista.example/a", pdf="https://revista.example/a.pdf", source="Revista", version="publishedVersion"),
        loc("https://repositorio.uni.example/handle/1", pdf="https://repositorio.uni.example/1.pdf",
            source="Repositorio Uni", version="acceptedVersion"),
        loc("https://arxiv.example/abs/2", version="submittedVersion"),
        loc("https://cerrado.example/x", is_oa=False),
    ])  # fmt: skip
    [r] = openalex.search("x", fetch=FakeFetch(response(w)), api_key=None, limit=5, timeout=10).results
    assert r.free_url == "https://revista.example/a.pdf"
    assert [(c.url, c.host, c.name, c.version) for c in r.other_copies] == [
        ("https://repositorio.uni.example/1.pdf", "repositorio.uni.example", "Repositorio Uni", "versión aceptada"),
        ("https://arxiv.example/abs/2", "arxiv.example", None, "versión enviada (preimpresión)"),
    ]  # la copia principal no se repite y la cerrada no cuenta


def test_repeated_and_non_web_copies_are_dropped():
    w = open_work([
        loc("https://repo.example/1"), loc("https://repo.example/1"), loc("javascript:alert(1)"), loc(None, pdf=None),
    ])  # fmt: skip
    [r] = openalex.search("x", fetch=FakeFetch(response(w)), api_key=None, limit=5, timeout=10).results
    assert [c.url for c in r.other_copies] == ["https://repo.example/1"]


def test_other_copies_are_capped():
    w = open_work([loc(f"https://repo{i}.example/x") for i in range(25)])
    [r] = openalex.search("x", fetch=FakeFetch(response(w)), api_key=None, limit=5, timeout=10).results
    assert len(r.other_copies) == openalex.MAX_OTHER_COPIES


def test_a_closed_work_has_no_other_copies():
    w = work(locations=[loc("https://repo.example/1", is_oa=False)])
    [r] = openalex.search("x", fetch=FakeFetch(response(w)), api_key=None, limit=5, timeout=10).results
    assert r.other_copies == ()


def test_an_unknown_version_is_left_out():
    w = open_work([loc("https://repo.example/1", version="draftVersionX")])
    [r] = openalex.search("x", fetch=FakeFetch(response(w)), api_key=None, limit=5, timeout=10).results
    assert r.other_copies[0].version is None
