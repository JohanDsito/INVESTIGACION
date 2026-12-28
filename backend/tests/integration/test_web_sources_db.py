"""Ruta ``GET /sources/search`` (CLAUDE.md §17, tarea 3).

Las fuentes se sustituyen por una función ``fetch`` falsa (``app.state.source_fetch``): sin red.
"""

import json
import logging
import threading
import time

import psycopg
import pytest
from fastapi.testclient import TestClient

from api.auth import create_processor_token, create_user, login
from api.db.config import connection_params
from api.db.load_json import load_document
from api.sources.http import FetchError
from api.web.app import create_app
from api.web.settings import Settings

pytestmark = pytest.mark.postgres

PW = "clave de prueba larga"
KEY = "clave-openalex-de-prueba-0123"


def oa_work(id_, title, year=2001, doi=None, status="closed", url="https://editorial.example/a"):
    is_oa = status != "closed"
    return {"id": f"https://openalex.org/{id_}", "doi": doi, "display_name": title, "publication_year": year,
            "type": "article", "language": "es", "authorships": [{"author": {"display_name": "Ana Pérez"}}],
            "primary_location": {"landing_page_url": url, "source": {"display_name": "Revista Inventada"}},
            "open_access": {"is_oa": is_oa, "oa_status": status, "oa_url": "https://repo.example/a.pdf" if is_oa else None},
            "best_oa_location": None}  # fmt: skip


def wb_doc(id_, title, date="2008-01-01T00:00:00Z"):
    return {"id": id_, "display_title": title, "docdt": date, "docty": "Report", "lang": "Spanish",
            "url": f"http://documents.worldbank.org/curated/en/{id_}", "pdfurl": f"http://documents.worldbank.org/{id_}.pdf"}  # fmt: skip


def eric_doc(id_, title, fulltext=0, url="https://www.editorial.example/libro/1"):
    return {"id": id_, "title": title, "author": ["Pérez, Ana"], "publicationdateyear": 2010,
            "publicationtype": ["Journal Articles"], "source": "Revista Inventada", "language": ["English"],
            "url": url, "e_fulltextauth": fulltext}  # fmt: skip


def lar_record(id_, title, rights="openAccess"):
    return {"id": id_, "title": title, "primaryAuthors": ["Gómez, Luis"], "publicationDates": ["2015"],
            "institutions": ["Universidad Inventada"], "formats": ["masterThesis"], "languages": ["spa"],
            "urls": [{"url": f"http://hdl.handle.net/1/{id_}"}],
            "rawData": {"network_name_str": "Colombia", "eu_rights_str_mv": [rights]}}  # fmt: skip


HOSTS = {"api.openalex.org": "openalex", "search.worldbank.org": "worldbank", "api.ies.ed.gov": "eric",
         "buscador.lareferencia.info": "lareferencia"}  # fmt: skip


class Sources:
    """Fuentes falsas: responden según el servidor de la dirección pedida. ERIC y LA Referencia
    responden vacías por defecto, así las pruebas de las dos primeras fuentes no cambian."""

    def __init__(self):
        self.oa = [oa_work("W1", "Determinantes de la calidad de la educación", doi="https://doi.org/10.1234/A"),
                   oa_work("W2", "Determinantes de la Calidad de la Educación", status="green"),
                   oa_work("W3", "Sociología reflexiva de la escuela", year=1999)]  # fmt: skip
        self.wb = [wb_doc("11", "La calidad de la educación en Colombia")]
        self.eric, self.lar, self.bodies = [], [], {}
        self.errors, self.delay, self.calls = {}, {}, []
        self.lock = threading.Lock()

    def __call__(self, url, headers, timeout):
        host = HOSTS[url.split("/")[2]]
        with self.lock:
            self.calls.append((host, url, dict(headers), timeout))
        time.sleep(self.delay.get(host, 0))
        if host in self.errors:
            raise self.errors[host]
        if host in self.bodies:
            return self.bodies[host]
        if host == "openalex":
            return json.dumps({"meta": {"count": 361}, "results": self.oa}).encode()
        if host == "eric":
            return json.dumps({"response": {"numFound": 149, "docs": self.eric}}).encode()
        if host == "lareferencia":
            return json.dumps({"status": "OK", "resultCount": 7299, "records": self.lar}).encode()
        return json.dumps({"total": 76, "documents": {f"D{d['id']}": d for d in self.wb}}).encode()


@pytest.fixture
def setup(migrated_db, make_document):
    doc = make_document()
    with psycopg.connect(migrated_db) as conn:
        load_document(conn, doc)
        conn.execute("UPDATE documents SET title = 'La calidad de la Educación en Colombia' WHERE doc_id = 'DOC-900'")
        create_user(conn, "investigador", PW)
        token = login(conn, "investigador", PW).token
        _, proc = create_processor_token(conn, "investigador")
    sources = Sources()
    app = create_app(Settings(database=connection_params(migrated_db), openalex_api_key=KEY, sources_timeout=2), store=None)
    app.state.source_fetch = sources
    with TestClient(app) as client:
        yield client, sources, token, proc


def _get(client, token, **params):
    return client.get("/sources/search", params={"q": "calidad de la educación", **params},
                      headers={"Authorization": f"Bearer {token}"})  # fmt: skip


def test_it_needs_a_web_session(setup):
    client, sources, _, proc = setup
    assert client.get("/sources/search", params={"q": "x"}).status_code == 401
    assert client.get("/sources/search", params={"q": "x"}, headers={"Authorization": f"Bearer {proc}"}).status_code == 403
    assert sources.calls == []


def test_both_sources_are_asked_and_nothing_is_hidden(setup):
    client, sources, token, _ = setup
    body = _get(client, token).json()
    assert {c[0] for c in sources.calls} == {"openalex", "worldbank", "eric", "lareferencia"}
    assert [(s["source"], s["name"], s["status"], s["total"]) for s in body["sources"]] == [
        ("openalex", "OpenAlex", "ok", 361), ("worldbank", "Banco Mundial", "ok", 76),
        ("eric", "ERIC", "ok", 149), ("lareferencia", "LA Referencia", "ok", 7299)]  # fmt: skip
    # W1 y W2 tienen el mismo título y año: los dos salen, W2 marcado justo debajo de W1
    assert [(r["number"], r["source"], r["source_id"]) for r in body["results"]] == [
        (1, "openalex", "W1"), (2, "openalex", "W2"),
        (3, "worldbank", "11"), (4, "openalex", "W3")]  # fmt: skip
    assert body["possible_duplicates"] == 1
    first, second = body["results"][:2]
    assert first["duplicate"] is None
    assert second["duplicate"] == {"of": 1, "reason": "same_title_year", "label": "mismo título y año"}
    assert first["source_name"] == "OpenAlex"
    # cada registro conserva su propio acceso y sus enlaces
    assert (first["access"], first["access_label"]) == ("no_known_free_copy", "Sin copia gratuita conocida")
    assert first["doi"] == "10.1234/a" and first["doi_url"] == "https://doi.org/10.1234/a"
    assert (second["access"], second["free_url"]) == ("legal_free_copy", "https://repo.example/a.pdf")


def test_closed_shows_where_to_get_it(setup):
    client, sources, token, _ = setup
    sources.oa = [oa_work("W9", "Un trabajo cerrado", doi="10.1234/z", url=None)]
    [r, _] = _get(client, token).json()["results"]
    assert r["access_label"] == "Sin copia gratuita conocida"
    assert r["free_url"] is None
    assert r["url"] == "https://doi.org/10.1234/z"


def test_a_result_already_in_the_library_is_marked(setup):
    client, _, token, _ = setup
    results = _get(client, token).json()["results"]
    marked = {r["title"]: r["in_library"] for r in results}
    assert marked["La calidad de la educación en Colombia"] == ["DOC-900"]
    assert marked["Sociología reflexiva de la escuela"] == []


def test_the_openalex_key_goes_in_a_header(setup):
    client, sources, token, _ = setup
    _get(client, token)
    [(_, url, headers, _)] = [c for c in sources.calls if c[0] == "openalex"]
    assert KEY not in url and headers["Authorization"] == f"Bearer {KEY}"


def test_one_failing_source_does_not_hide_the_other(setup):
    client, sources, token, _ = setup
    sources.errors["worldbank"] = FetchError("timeout")
    response = _get(client, token)
    assert response.status_code == 200
    body = response.json()
    wb = next(s for s in body["sources"] if s["source"] == "worldbank")
    assert (wb["status"], wb["message"]) == ("error", "El Banco Mundial no respondió a tiempo.")
    assert body["results"] and all(r["source"] == "openalex" for r in body["results"])


def test_a_source_slower_than_the_limit_is_cut(setup):
    client, sources, token, _ = setup
    sources.delay["worldbank"] = 4  # el límite de la prueba es 2 s
    start = time.perf_counter()
    body = _get(client, token).json()
    assert time.perf_counter() - start < 3.5
    wb = next(s for s in body["sources"] if s["source"] == "worldbank")
    assert wb["status"] == "error" and "no respondió a tiempo" in wb["message"]


def test_one_source_can_be_chosen(setup):
    client, sources, token, _ = setup
    body = _get(client, token, source="worldbank").json()
    assert {c[0] for c in sources.calls} == {"worldbank"}
    assert [s["source"] for s in body["sources"]] == ["worldbank"]


def test_bad_parameters_are_rejected_in_spanish(setup):
    client, sources, token, _ = setup
    h = {"Authorization": f"Bearer {token}"}
    assert client.get("/sources/search", params={"q": "   "}, headers=h).status_code in (400, 422)
    assert client.get("/sources/search", params={"q": "x", "limit": 51}, headers=h).status_code == 422
    assert client.get("/sources/search", params={"q": "x", "source": "google"}, headers=h).status_code == 422
    assert sources.calls == []


def test_without_a_key_there_is_a_notice(migrated_db):
    app = create_app(Settings(database=connection_params(migrated_db), sources_timeout=2), store=None)
    app.state.source_fetch = Sources()
    with psycopg.connect(migrated_db) as conn:
        create_user(conn, "investigador", PW)
        token = login(conn, "investigador", PW).token
    with TestClient(app) as client:
        body = _get(client, token).json()
    assert any("OpenAlex se consulta sin clave" in n for n in body["notes"])


def test_the_query_never_reaches_the_logs(setup, caplog):
    client, _, token, _ = setup
    with caplog.at_level(logging.DEBUG):
        _get(client, token, q="frase muy secreta del investigador")
    assert "frase muy secreta" not in caplog.text
    assert KEY not in caplog.text


def test_world_bank_results_carry_their_document_group(setup):
    client, sources, token, _ = setup
    sources.wb = [{**wb_doc("11", "Un estudio"), "majdocty": "Publications & Research"},
                  {**wb_doc("12", "Un plan de compras"), "docty": "Procurement Plan", "majdocty": "Project Documents"}]  # fmt: skip
    body = _get(client, token).json()
    groups = {r["source_id"]: (r["doc_group"], r["doc_group_label"]) for r in body["results"]}
    assert groups["11"] == ("study", "Estudio o informe")
    assert groups["12"] == ("project_admin", "Documento administrativo de proyecto")
    assert groups["W1"] == (None, None)  # OpenAlex no tiene esta clasificación
    assert body["worldbank_scope"] == "all"
    [wb_call] = [c for c in sources.calls if c[0] == "worldbank"]
    assert "majdocty_exact" not in wb_call[1] and "docty_exact" not in wb_call[1]


@pytest.mark.parametrize(("scope", "calls"), [("studies", 1), ("studies_evaluations", 2)])
def test_the_world_bank_scope_reaches_the_source(setup, scope, calls):
    client, sources, token, _ = setup
    body = _get(client, token, wb_scope=scope).json()
    assert body["worldbank_scope"] == scope
    wb_calls = [c for c in sources.calls if c[0] == "worldbank"]
    assert len(wb_calls) == calls
    assert all("majdocty_exact" in c[1] or "docty_exact" in c[1] for c in wb_calls)
    assert [c for c in sources.calls if c[0] == "openalex"]  # OpenAlex, igual que siempre


def test_an_unknown_world_bank_scope_is_rejected(setup):
    client, sources, token, _ = setup
    r = _get(client, token, wb_scope="admin")
    assert r.status_code == 422 and "error" in r.json()
    assert sources.calls == []


def test_other_open_copies_reach_the_screen(setup):
    client, sources, token, _ = setup
    w = oa_work("W5", "Un trabajo con varias copias", status="green")
    w["locations"] = [
        {"is_oa": True, "landing_page_url": "https://repo.example/a.pdf", "pdf_url": None, "version": None, "source": None},
        {"is_oa": True, "landing_page_url": "https://otro.repo.example/h/1", "pdf_url": "https://otro.repo.example/1.pdf",
         "version": "acceptedVersion", "source": {"display_name": "Repositorio Uno"}},
    ]  # fmt: skip
    sources.oa = [w]
    [r] = [x for x in _get(client, token).json()["results"] if x["source_id"] == "W5"]
    assert r["free_url"] == "https://repo.example/a.pdf"
    assert r["other_copies"] == [{"url": "https://otro.repo.example/1.pdf", "host": "otro.repo.example",
                                  "name": "Repositorio Uno", "version": "versión aceptada"}]  # fmt: skip
    wb = [x for x in _get(client, token).json()["results"] if x["source"] == "worldbank"][0]
    assert wb["other_copies"] == []


# --- ERIC, LA Referencia y enlaces manuales (CLAUDE.md §18, tarea 2) ------------------------------


def test_eric_and_la_referencia_results_come_with_their_access_and_links(setup):
    client, sources, token, _ = setup
    sources.eric = [eric_doc("EJ1", "Educational quality in an invented country"),
                    eric_doc("ED2", "An invented report", fulltext=1, url=None)]  # fmt: skip
    sources.lar = [lar_record("CO_1", "Una tesis inventada"), lar_record("CO_2", "Otra tesis", rights="embargoedAccess")]
    results = {r["source_id"]: r for r in _get(client, token).json()["results"]}
    ej1, ed2, co1, co2 = results["EJ1"], results["ED2"], results["CO_1"], results["CO_2"]
    assert (ej1["source_name"], ej1["access"], ej1["access_label"]) == ("ERIC", "not_stated", "Acceso no indicado por la fuente")
    assert ej1["url"] == "https://eric.ed.gov/?id=EJ1"
    assert ej1["publisher_url"] == "https://www.editorial.example/libro/1"
    assert (ed2["access"], ed2["free_url"]) == ("free", "https://files.eric.ed.gov/fulltext/ED2.pdf")
    assert (co1["source_name"], co1["access_label"], co1["free_url"]) == (
        "LA Referencia", "Versión gratuita legal", "http://hdl.handle.net/1/CO_1")  # fmt: skip
    assert co1["venue"] == "Universidad Inventada (Colombia)"
    assert (co2["access_label"], co2["free_url"]) == ("Sin copia gratuita conocida", None)
    assert results["W1"]["publisher_url"] is None


def test_the_cepal_repository_link_is_always_offered_with_the_query(setup):
    """§18: la API de la CEPAL no se usa (su robots.txt lo prohíbe); el investigador busca a mano."""
    client, sources, token, _ = setup
    body = _get(client, token).json()
    assert body["manual_links"] == [{
        "key": "cepal", "label": "Buscar en el repositorio de la CEPAL",
        "url": "https://repositorio.cepal.org/search?query=calidad+de+la+educaci%C3%B3n",
    }]  # fmt: skip
    assert not any("cepal" in c[1] for c in sources.calls)


@pytest.mark.parametrize(
    "error, body", [(FetchError("http", 403, b"<html>"), None), (None, b"<!DOCTYPE html><html>robot</html>")]
)
def test_a_blocked_la_referencia_is_shown_with_a_manual_link_and_the_rest_still_comes(setup, caplog, error, body):
    """§18: no se esquiva ni se reintenta; se ofrece buscar a mano y queda un aviso en el registro."""
    client, sources, token, _ = setup
    if error:
        sources.errors["lareferencia"] = error
    else:
        sources.bodies["lareferencia"] = body
    with caplog.at_level(logging.WARNING):
        response = _get(client, token, q="frase secreta")
    assert response.status_code == 200
    out = response.json()
    lar = next(s for s in out["sources"] if s["source"] == "lareferencia")
    assert lar["status"] == "blocked"
    assert "no se intenta esquivar" in lar["message"]
    assert len([c for c in sources.calls if c[0] == "lareferencia"]) == 1
    assert {"key": "lareferencia", "label": "Buscar en LA Referencia",
            "url": "https://buscador.lareferencia.info/Search/Results?lookfor=frase+secreta"} in out["manual_links"]  # fmt: skip
    assert any(r["source"] == "openalex" for r in out["results"])
    assert "LA Referencia" in caplog.text and "bloque" in caplog.text
    assert "frase secreta" not in caplog.text


def test_a_disabled_source_is_not_asked_and_says_so(migrated_db):
    app = create_app(Settings(database=connection_params(migrated_db), openalex_api_key=KEY, sources_timeout=2,
                              sources_disabled=("lareferencia",)), store=None)  # fmt: skip
    sources = Sources()
    app.state.source_fetch = sources
    with psycopg.connect(migrated_db) as conn:
        create_user(conn, "investigador", PW)
        token = login(conn, "investigador", PW).token
    with TestClient(app) as client:
        body = _get(client, token).json()
        only = _get(client, token, source="lareferencia").json()
    assert "lareferencia" not in {c[0] for c in sources.calls}
    lar = next(s for s in body["sources"] if s["source"] == "lareferencia")
    assert lar["status"] == "disabled"
    assert "desactivada" in lar["message"]
    assert any(link["key"] == "lareferencia" for link in body["manual_links"])
    assert [s["status"] for s in only["sources"]] == ["disabled"]
    assert only["results"] == []


def test_a_working_la_referencia_has_no_manual_link(setup):
    client, _, token, _ = setup
    assert [link["key"] for link in _get(client, token).json()["manual_links"]] == ["cepal"]


@pytest.mark.parametrize("name", ["eric", "lareferencia"])
def test_the_new_sources_can_be_chosen_alone(setup, name):
    client, sources, token, _ = setup
    body = _get(client, token, source=name).json()
    assert {c[0] for c in sources.calls} == {name}
    assert [s["source"] for s in body["sources"]] == [name]


def test_the_attribution_names_every_source(setup):
    client, _, token, _ = setup
    attribution = _get(client, token).json()["attribution"]
    for name in ("OpenAlex", "Banco Mundial", "ERIC", "LA Referencia"):
        assert name in attribution
