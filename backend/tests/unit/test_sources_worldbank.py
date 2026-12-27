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


# --- Tipo de documento (propuesta aprobada el 27 dic. 2026) ------------------------------------------


class ByFilter:
    """Responde distinto según el filtro de tipo de la dirección pedida."""

    def __init__(self, studies=(), evaluations=(), everything=(), totals=(None, None, None), error_on="ninguna"):
        self.answers = {"majdocty_exact": (studies, totals[0]), "docty_exact": (evaluations, totals[1]),
                        None: (everything, totals[2])}  # fmt: skip
        self.error_on, self.calls = error_on, []

    def __call__(self, url, headers, timeout):
        query = parse_qs(urlsplit(url).query)
        self.calls.append(query)
        key = next((k for k in ("majdocty_exact", "docty_exact") if k in query), None)
        if key == self.error_on:
            raise FetchError("timeout")
        docs, total = self.answers[key]
        return response(*docs, total=total)


@pytest.mark.parametrize(
    ("docty", "majdocty", "group", "label"),
    [
        ("Policy Research Working Paper", "Publications & Research", "study", "Estudio o informe"),
        ("Publication", "Publications; Publications & Research", "study", "Estudio o informe"),
        ("Other Education Study", "Economic & Sector Work", "study", "Estudio o informe"),
        ("Country Partnership Framework", "Country Focus", "study", "Estudio o informe"),
        ("IEG Evaluation", "Publications & Research", "study", "Estudio o informe"),
        ("Implementation Completion and Results Report", "Project Documents", "project_evaluation",
         "Evaluación o diseño de proyecto"),
        ("Project Appraisal Document", "Project Documents", "project_evaluation", "Evaluación o diseño de proyecto"),
        ("Aide Memoire", "Project Documents", "project_evaluation", "Evaluación o diseño de proyecto"),
        ("Procurement Plan", "Project Documents", "project_admin", "Documento administrativo de proyecto"),
        ("Environmental Assessment", "Project Documents", "project_admin", "Documento administrativo de proyecto"),
        ("Indigenous Peoples Plan", "Project Documents", "project_admin", "Documento administrativo de proyecto"),
        ("Board Report", "Board Documents", "other", "Otro"),
        ("Minutes", None, "other", "Otro"),
        (None, None, "other", "Otro"),
    ],
)
def test_each_document_gets_its_group(docty, majdocty, group, label):
    d = doc(docty=docty, majdocty=majdocty)
    [r] = worldbank.search("x", fetch=FakeFetch(response(d)), limit=5, timeout=10).results
    assert r.doc_group == group
    assert worldbank.GROUP_LABELS[group] == label


def test_the_group_field_is_asked_for():
    fetch = FakeFetch(response())
    worldbank.search("x", fetch=fetch, limit=5, timeout=10)
    assert "majdocty" in parse_qs(urlsplit(fetch.calls[0][0]).query)["fl"][0].split(",")


def test_everything_is_one_request_without_type_filters():
    fetch = ByFilter(everything=[doc("1")], totals=(None, None, 882))
    page = worldbank.search("x", fetch=fetch, limit=20, timeout=10, scope="all")
    [query] = fetch.calls
    assert "majdocty_exact" not in query and "docty_exact" not in query
    assert page.total == 882


def test_studies_only_filters_by_the_study_groups():
    fetch = ByFilter(studies=[doc("1", majdocty="Publications & Research")], totals=(350, None, None))
    page = worldbank.search("x", fetch=fetch, limit=20, timeout=10, scope="studies")
    [query] = fetch.calls
    assert query["majdocty_exact"] == ["Publications & Research^Publications^Economic & Sector Work^Country Focus"]
    assert page.total == 350 and [r.source_id for r in page.results] == ["1"]


def test_studies_and_evaluations_ask_twice_and_alternate():
    """La API no combina dos campos en O (verificado: dan 0 juntos): dos consultas, una por campo."""
    studies = [doc(str(i), majdocty="Publications & Research") for i in (1, 2, 3)]
    evaluations = [doc(str(i), docty="Project Appraisal Document", majdocty="Project Documents") for i in (7, 8)]
    fetch = ByFilter(studies=studies, evaluations=evaluations, totals=(350, 230, None))
    page = worldbank.search("x", fetch=fetch, limit=4, timeout=10, scope="studies_evaluations")
    assert len(fetch.calls) == 2
    docty = next(q for q in fetch.calls if "docty_exact" in q)["docty_exact"][0].split("^")
    assert "Implementation Completion and Results Report" in docty and "Procurement Plan" not in docty
    assert all(q["rows"] == ["4"] for q in fetch.calls)
    assert [(r.source_id, r.rank) for r in page.results] == [("1", 1), ("7", 2), ("2", 3), ("8", 4)]
    assert page.total == 580


def test_a_document_in_both_answers_appears_once():
    same = doc("5", docty="Project Appraisal Document", majdocty="Publications & Research")
    fetch = ByFilter(studies=[same, doc("6")], evaluations=[same], totals=(2, 1, None))
    page = worldbank.search("x", fetch=fetch, limit=10, timeout=10, scope="studies_evaluations")
    assert [r.source_id for r in page.results] == ["5", "6"]


def test_if_one_of_the_two_requests_fails_the_source_fails():
    """Sin mezclar resultados a medias: el investigador ve que el Banco Mundial falló."""
    fetch = ByFilter(studies=[doc("1")], error_on="docty_exact")
    with pytest.raises(SourceError) as exc:
        worldbank.search("x", fetch=fetch, limit=10, timeout=10, scope="studies_evaluations")
    assert "no respondió a tiempo" in str(exc.value)


def test_an_unknown_scope_is_rejected():
    with pytest.raises(ValueError):
        worldbank.search("x", fetch=FakeFetch(response()), limit=5, timeout=10, scope="admin")
