"""Cliente del Banco Mundial, Documents & Reports (CLAUDE.md §17, tarea 2).

Sin red: respuestas inventadas con la forma de las reales (tarea 0): ``documents`` es un objeto con
claves ``D<id>`` y los campos de varios valores son objetos ``{"0": …}``.
"""

import json
from urllib.parse import parse_qs, urlsplit

import pytest

from api.sources import worldbank
from api.sources.http import FetchError
from api.sources.model import Access, SourceError


def doc(id_="733082", **over):
    base = {
        "id": id_,
        "display_title": "Colombia - Proyecto inventado de educación secundaria",
        "docdt": "1993-11-19T05:00:00Z",
        "docty": "Memorandum & Recommendation of the President",
        "count": "Colombia",
        "lang": "Spanish",
        "pdfurl": "http://documents.worldbank.org/curated/en/111/pdf/inventado.pdf",
        "url": "http://documents.worldbank.org/curated/en/111",
        "authors": {"0": {"author": "Pérez, Ana"}, "1": {"author": "Gómez, Luis"}},
    }
    base.update(over)
    return base


def response(*docs, total=None):
    documents = {f"D{d['id']}": d for d in docs}
    documents["facets"] = {}  # a veces llega dentro de documents
    return json.dumps({"rows": len(docs), "os": 0, "page": 1, "total": len(docs) if total is None else total,
                       "documents": documents}).encode()  # fmt: skip


class FakeFetch:
    def __init__(self, body=b"", error=None):
        self.body, self.error, self.calls = body, error, []

    def __call__(self, url, headers, timeout):
        self.calls.append((url, dict(headers), timeout))
        if self.error:
            raise self.error
        return self.body


def test_the_request_sends_the_query_as_written():
    """El Banco Mundial no ignora las tildes (tarea 0): la consulta va tal como se escribió."""
    fetch = FakeFetch(response())
    worldbank.search("calidad de la educación", fetch=fetch, limit=25, timeout=10)
    [(url, headers, timeout)] = fetch.calls
    parts = urlsplit(url)
    assert (parts.scheme, parts.netloc, parts.path) == ("https", "search.worldbank.org", "/api/v3/wds")
    query = parse_qs(parts.query)
    assert query["qterm"] == ["calidad de la educación"]
    assert query["format"] == ["json"]
    assert query["rows"] == ["25"] and query["os"] == ["0"]
    assert headers == {} and timeout == 10


def test_the_limit_is_bounded():
    with pytest.raises(ValueError):
        worldbank.search("x", fetch=FakeFetch(response()), limit=101, timeout=10)


def test_a_document_becomes_a_common_result():
    page = worldbank.search("x", fetch=FakeFetch(response(doc(), total=738)), limit=5, timeout=10)
    assert page.total == 738
    [r] = page.results
    assert (r.source, r.source_id, r.rank) == ("worldbank", "733082", 1)
    assert r.title == "Colombia - Proyecto inventado de educación secundaria"
    assert r.authors == ("Pérez, Ana", "Gómez, Luis")
    assert r.year == 1993
    assert r.venue == "Banco Mundial"
    assert r.doc_type == "Memorandum & Recommendation of the President"
    assert r.language == "Spanish"
    assert r.doi is None
    assert r.access is Access.FREE  # documentos públicos
    assert r.url == "http://documents.worldbank.org/curated/en/111"
    assert r.free_url == "http://documents.worldbank.org/curated/en/111/pdf/inventado.pdf"


def test_the_facets_entry_is_not_a_document():
    page = worldbank.search("x", fetch=FakeFetch(response(doc("1"), doc("2"))), limit=5, timeout=10)
    assert [(r.source_id, r.rank) for r in page.results] == [("1", 1), ("2", 2)]


def test_missing_fields_stay_empty():
    bare = {"id": "9"}
    [r] = worldbank.search("x", fetch=FakeFetch(response(bare)), limit=5, timeout=10).results
    assert (r.title, r.authors, r.year, r.url, r.free_url, r.doc_type, r.language) == (None, (), None, None, None, None, None)
    assert r.access is Access.FREE


def test_a_total_written_as_text_is_read():
    body = json.loads(response(doc()))
    body["total"] = "106"
    page = worldbank.search("x", fetch=FakeFetch(json.dumps(body).encode()), limit=5, timeout=10)
    assert page.total == 106


def test_a_bad_date_leaves_the_year_empty():
    [r] = worldbank.search("x", fetch=FakeFetch(response(doc(docdt="sin fecha"))), limit=5, timeout=10).results
    assert r.year is None


def test_an_empty_documents_object_gives_no_results():
    body = json.dumps({"total": 0, "documents": {}}).encode()
    page = worldbank.search("x", fetch=FakeFetch(body), limit=5, timeout=10)
    assert (page.total, page.results) == (0, ())


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (FetchError("timeout"), "El Banco Mundial no respondió a tiempo"),
        (FetchError("network"), "No se pudo conectar con el Banco Mundial"),
        (FetchError("http", 503, b""), "El Banco Mundial respondió con un error (HTTP 503)"),
    ],
)
def test_errors_become_spanish_messages(error, message):
    with pytest.raises(SourceError) as exc:
        worldbank.search("x", fetch=FakeFetch(error=error), limit=5, timeout=10)
    assert message in str(exc.value)


def test_an_unreadable_answer_is_an_error():
    with pytest.raises(SourceError) as exc:
        worldbank.search("x", fetch=FakeFetch(b"<html>"), limit=5, timeout=10)
    assert "El Banco Mundial devolvió una respuesta que no se entiende" in str(exc.value)


def test_an_empty_query_is_rejected_before_asking():
    fetch = FakeFetch(response())
    with pytest.raises(ValueError):
        worldbank.search("  ", fetch=fetch, limit=5, timeout=10)
    assert fetch.calls == []
