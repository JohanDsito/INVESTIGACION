"""Búsqueda web en «Buscar fuentes» (CLAUDE.md §21, tarea 1): grupos de sitios con Tavily, contador del mes,
respaldo de Brave y aviso de cupo agotado. Sin red: Tavily (POST) y las demás fuentes (GET) son falsas.
"""

import json
import logging
import threading

import psycopg
import pytest
from fastapi.testclient import TestClient

from api.auth import create_processor_token, create_user, login
from api.db.config import connection_params
from api.db.load_json import load_document
from api.sources import web
from api.sources.http import FetchError
from api.web.app import create_app
from api.web.settings import Settings

pytestmark = pytest.mark.postgres

PW = "clave de prueba larga"
TAVILY = "tvly-clave-de-prueba-0123456789"
BRAVE = "brave-clave-de-prueba-0123456789"
GROUP_OF = {tuple(g.domains): key for key, g in web.GROUPS.items()}
FIRST_SITE = {key: g.sites[0].domain for key, g in web.GROUPS.items()}


class Tavily:
    """Tavily falso: responde según los dominios pedidos (un resultado por grupo, en su primer sitio)."""

    def __init__(self):
        self.calls, self.error, self.credits, self.lock = [], None, 1, threading.Lock()

    def __call__(self, url, payload, headers, timeout):
        group = GROUP_OF[tuple(payload["include_domains"])]
        with self.lock:
            self.calls.append((url, payload, dict(headers), group))
        if self.error:
            raise self.error
        site = FIRST_SITE[group]
        return json.dumps({"results": [{"title": f"Página de {site} sobre calidad", "url": f"https://www.{site}/p1",
                                        "content": "Un fragmento corto.", "published_date": "2019-08-20"}],
                           "usage": {"credits": self.credits}}).encode()  # fmt: skip


class Others:
    """GET: las cuatro fuentes académicas vacías, el uso oficial de Tavily y Brave."""

    def __init__(self):
        self.calls, self.usage, self.usage_error, self.brave_error = [], None, FetchError("timeout"), None
        self.lock = threading.Lock()

    def __call__(self, url, headers, timeout):
        host = url.split("/")[2]
        with self.lock:
            self.calls.append((host, url, dict(headers)))
        if host == "api.tavily.com":
            if self.usage is None:
                raise self.usage_error
            return json.dumps({"key": {"usage": 0, "limit": None},
                               "account": {"plan_usage": self.usage, "plan_limit": 1000}}).encode()  # fmt: skip
        if host == "api.search.brave.com":
            if self.brave_error:
                raise self.brave_error
            return json.dumps({"web": {"results": [{"title": "De Brave", "url": "https://www.semana.com/b",
                                                    "description": "Desc."}]}}).encode()  # fmt: skip
        if host == "api.openalex.org":
            return json.dumps({"meta": {"count": 0}, "results": []}).encode()
        if host == "api.ies.ed.gov":
            return json.dumps({"response": {"numFound": 0, "docs": []}}).encode()
        if host == "buscador.lareferencia.info":
            return json.dumps({"status": "OK", "resultCount": 0, "records": []}).encode()
        return json.dumps({"total": 0, "documents": {}}).encode()


def make_client(migrated_db, make_document, **settings):
    doc = make_document()
    with psycopg.connect(migrated_db) as conn:
        load_document(conn, doc)
        create_user(conn, "investigador", PW)
        token = login(conn, "investigador", PW).token
        _, proc = create_processor_token(conn, "investigador")
    app = create_app(Settings(database=connection_params(migrated_db), sources_timeout=2, **settings), store=None)
    tav, others = Tavily(), Others()
    app.state.web_post = tav
    app.state.source_fetch = others
    return app, token, proc, tav, others


@pytest.fixture
def setup(migrated_db, make_document):
    app, token, proc, tav, others = make_client(migrated_db, make_document, tavily_api_key=TAVILY)
    with TestClient(app) as client:
        yield client, token, proc, tav, others, migrated_db


ALL = ["openalex", "worldbank", "eric", "lareferencia", *web.GROUP_KEYS]


def _get(client, token, source=None, **params):
    query = {"q": "calidad de la educación", "q_en": "education quality", **params}
    pairs = list(query.items()) + [("source", s) for s in (source or ALL)]
    return client.get("/sources/search", params=pairs, headers={"Authorization": f"Bearer {token}"})


def _credits(db):
    with psycopg.connect(db) as conn:
        return dict(conn.execute("SELECT provider, credits FROM admin.web_search_usage").fetchall())


def test_the_web_routes_need_a_web_session(setup):
    client, _, proc, tav, _, _ = setup
    assert client.get("/sources/web").status_code == 401
    assert client.get("/sources/web", headers={"Authorization": f"Bearer {proc}"}).status_code == 403
    assert tav.calls == []


def test_one_query_per_group_only_in_spanish_by_default(setup):
    client, token, _, tav, _, _ = setup
    body = _get(client, token).json()
    assert body["english"]["searched"] is True  # las fuentes académicas sí buscan en inglés
    assert sorted(c[3] for c in tav.calls) == ["web_gov", "web_org", "web_press"]
    assert {c[1]["query"] for c in tav.calls} == {"calidad de la educación"}
    for url, payload, headers, _ in tav.calls:
        assert headers == {"Authorization": f"Bearer {TAVILY}"}
        assert payload["include_raw_content"] is False
    statuses = {s["source"]: s for s in body["sources"]}
    assert statuses["web_gov"]["name"] == "Web · Gobierno de Colombia"
    assert statuses["web_gov"]["status"] == "ok"
    assert [lang["language"] for lang in statuses["web_gov"]["languages"]] == ["es"]


def test_the_english_box_for_the_web_doubles_the_queries(setup):
    client, token, _, tav, _, _ = setup
    _get(client, token, web_english="true")
    assert len(tav.calls) == 6
    assert {c[1]["query"] for c in tav.calls} == {"calidad de la educación", "education quality"}


def test_each_web_result_has_title_link_snippet_date_and_platform(setup):
    client, token, *_ = setup
    results = [r for r in _get(client, token).json()["results"] if r["source"].startswith("web_")]
    gov = next(r for r in results if r["source"] == "web_gov")
    assert gov["title"] == "Página de mineducacion.gov.co sobre calidad"
    assert gov["url"] == "https://www.mineducacion.gov.co/p1"
    assert gov["snippet"] == "Un fragmento corto."
    assert gov["published"] == "2019-08-20"
    assert gov["venue"] == "Ministerio de Educación Nacional (MEN)"
    assert gov["access_label"] == "Acceso no indicado por la fuente"
    assert gov["source_name"] == "Web · Gobierno de Colombia"


def test_the_credits_are_counted_in_the_month_and_nothing_of_the_query_is_stored(setup):
    client, token, _, tav, _, db = setup
    _get(client, token)
    tav.credits = 2
    _get(client, token, source=["web_press"])
    assert _credits(db) == {"tavily": 5}
    with psycopg.connect(db) as conn:
        dump = json.dumps(conn.execute("SELECT * FROM admin.web_search_usage").fetchall(), default=str)
        log = json.dumps(conn.execute("SELECT * FROM admin.audit_log").fetchall(), default=str)
    assert "calidad" not in dump and "calidad" not in log


def test_the_answer_says_how_many_web_searches_are_left_counted_by_the_system(setup):
    client, token, *_ = setup
    usage = _get(client, token).json()["web"]["usage"]
    assert usage["origin"] == "system"  # el uso oficial falló (tiempo agotado)
    assert (usage["used"], usage["limit"], usage["remaining_searches"]) == (3, 1000, 332)
    assert usage["resets_on"].endswith("-01")


def test_the_official_tavily_usage_is_used_when_it_answers(setup):
    client, token, _, _, others, _ = setup
    others.usage = 400
    body = client.get("/sources/web", headers={"Authorization": f"Bearer {token}"}).json()
    assert (body["usage"]["origin"], body["usage"]["used"], body["usage"]["remaining_searches"]) == ("tavily", 400, 200)
    usage_calls = [c for c in others.calls if c[0] == "api.tavily.com"]
    assert usage_calls[0][2] == {"Authorization": f"Bearer {TAVILY}"}
    # una búsqueda suma sus créditos al número oficial sin volver a pedirlo (como mucho cada 5 min)
    usage = _get(client, token).json()["web"]["usage"]
    assert (usage["origin"], usage["used"]) == ("tavily", 403)
    assert len([c for c in others.calls if c[0] == "api.tavily.com"]) == 1


def test_the_web_info_lists_the_groups_and_sites_with_the_priority_first(setup):
    client, token, *_ = setup
    body = client.get("/sources/web", headers={"Authorization": f"Bearer {token}"}).json()
    assert body["configured"] is True and body["brave"] is False
    assert [g["key"] for g in body["groups"]] == ["web_gov", "web_org", "web_press"]
    gov = body["groups"][0]
    assert gov["label"] == "Gobierno de Colombia"
    assert gov["sites"][0] == {"domain": "mineducacion.gov.co", "name": "Ministerio de Educación Nacional (MEN)",
                               "priority": True}  # fmt: skip
    assert "Tavily" in body["privacy"] and "entrenar" in body["privacy"]


def test_without_brave_an_exhausted_quota_gives_one_notice_and_the_other_sources_still_answer(setup):
    client, token, _, tav, others, db = setup
    tav.error = FetchError("http", 432, b'{"detail": {"error": "limit"}}')
    body = _get(client, token).json()
    statuses = {s["source"]: s["status"] for s in body["sources"]}
    assert [statuses[g] for g in web.GROUP_KEYS] == ["quota", "quota", "quota"]
    assert statuses["openalex"] == "ok" and statuses["lareferencia"] == "ok"
    assert body["web"]["quota_exhausted"] is True
    assert body["web"]["notice"] == "Se acabaron las búsquedas web de este mes; vuelven el 1.º"
    assert not [c for c in others.calls if c[0] == "api.search.brave.com"]
    assert _credits(db) == {}  # un 432 no gasta créditos


def test_with_brave_an_exhausted_tavily_falls_back_and_says_so(migrated_db, make_document):
    app, token, _, tav, others = make_client(migrated_db, make_document, tavily_api_key=TAVILY, brave_api_key=BRAVE)
    tav.error = FetchError("http", 433, b"{}")
    with TestClient(app) as client:
        body = _get(client, token, source=["web_press"]).json()
    [status] = body["sources"]
    assert (status["status"], status["provider"]) == ("ok", "brave")
    assert body["web"]["provider"] == "brave"
    assert body["results"][0]["title"] == "De Brave"
    [brave_call] = [c for c in others.calls if c[0] == "api.search.brave.com"]
    assert brave_call[2] == {"X-Subscription-Token": BRAVE}
    assert _credits(migrated_db) == {"brave": 1}


def test_without_any_key_the_web_groups_are_not_configured_and_nothing_is_asked(migrated_db, make_document):
    app, token, _, tav, others = make_client(migrated_db, make_document)
    with TestClient(app) as client:
        default = client.get("/sources/search", params={"q": "calidad"}, headers={"Authorization": f"Bearer {token}"}).json()
        body = _get(client, token, source=["openalex", "web_gov"]).json()
        info = client.get("/sources/web", headers={"Authorization": f"Bearer {token}"}).json()
    assert [s["source"] for s in default["sources"]] == ["openalex", "worldbank", "eric", "lareferencia"]
    assert default["web"]["asked"] is False
    statuses = {s["source"]: s for s in body["sources"]}
    assert statuses["web_gov"]["status"] == "disabled"
    assert "falta la clave de Tavily" in statuses["web_gov"]["message"]
    assert statuses["openalex"]["status"] == "ok"
    assert body["web"]["configured"] is False and body["web"]["usage"] is None
    assert (info["configured"], info["usage"]) == (False, None)
    assert tav.calls == []
    assert not [c for c in others.calls if c[0] == "api.tavily.com"]


def test_choosing_only_academic_sources_does_not_spend_credits(setup):
    client, token, _, tav, _, db = setup
    _get(client, token, source=["openalex"])
    assert tav.calls == [] and _credits(db) == {}
    client.get("/sources/search", params={"q": "calidad"}, headers={"Authorization": f"Bearer {token}"})
    assert tav.calls == [] and _credits(db) == {}  # sin «source», solo las fuentes académicas


def test_neither_the_query_nor_the_key_reach_the_logs(setup, caplog):
    client, token, _, tav, _, _ = setup
    tav.error = FetchError("http", 500, b"")
    with caplog.at_level(logging.DEBUG):
        _get(client, token, q="frase muy particular de prueba")
    text = caplog.text
    assert "frase muy particular" not in text and TAVILY not in text
