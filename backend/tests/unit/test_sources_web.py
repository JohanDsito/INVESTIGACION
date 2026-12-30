"""Búsqueda web en sitios elegidos (CLAUDE.md §21, tarea 1): grupos, plataforma y respaldo Tavily → Brave."""

import json

import pytest

from api.sources import web
from api.sources.http import FetchError
from api.sources.model import SOURCE_NAMES, Access, SourceError, SourceQuotaExhausted
from api.sources.tavily import CreditMeter


def tavily_answer(*urls, credits=1):
    return json.dumps({"results": [{"title": f"Título {i}", "url": u, "content": "Fragmento.",
                                    "published_date": "2021-03-04"} for i, u in enumerate(urls, 1)],
                       "usage": {"credits": credits}}).encode()  # fmt: skip


def brave_answer(*urls):
    return json.dumps({"web": {"results": [{"title": f"B {i}", "url": u, "description": "Desc."}
                                           for i, u in enumerate(urls, 1)]}}).encode()  # fmt: skip


class FakePost:
    def __init__(self, body=b"", error=None):
        self.body, self.error, self.calls = body, error, []

    def __call__(self, url, payload, headers, timeout):
        self.calls.append(payload)
        if self.error:
            raise self.error
        return self.body


class FakeFetch:
    def __init__(self, body=b"", error=None):
        self.body, self.error, self.calls = body, error, []

    def __call__(self, url, headers, timeout):
        self.calls.append(url)
        if self.error:
            raise self.error
        return self.body


QUOTA = FetchError("http", 432, b'{"detail": {"error": "limit"}}')


# --- Los grupos de sitios --------------------------------------------------------------------------


def test_three_groups_with_their_names_in_the_source_list():
    assert web.GROUP_KEYS == ("web_gov", "web_org", "web_press")
    for key in web.GROUP_KEYS:
        assert key in SOURCE_NAMES
        assert web.GROUPS[key].sites


def test_domains_are_bare_unique_and_within_the_tavily_limit():
    domains = [s.domain for g in web.GROUPS.values() for s in g.sites]
    assert len(domains) == len(set(domains))
    assert len(domains) <= 300
    for d in domains:
        assert d == d.lower().strip()
        assert not d.startswith(("www.", "http")) and "/" not in d and "." in d


def test_the_clients_priority_comes_first_in_each_group():
    for group in web.GROUPS.values():
        flags = [s.priority for s in group.sites]
        assert flags == sorted(flags, reverse=True), group.label
    priority = {s.domain for g in web.GROUPS.values() for s in g.sites if s.priority}
    assert {"mineducacion.gov.co", "icfes.gov.co", "dnp.gov.co", "archivogeneral.gov.co", "iadb.org",
            "fecode.edu.co", "ascun.org.co", "elespectador.com", "eltiempo.com", "semana.com"} == priority  # fmt: skip


@pytest.mark.parametrize("url, name", [
    ("https://www.mineducacion.gov.co/1780/x.pdf", "Ministerio de Educación Nacional (MEN)"),
    ("https://mineducacion.gov.co/a", "Ministerio de Educación Nacional (MEN)"),
    ("https://unesdoc.unesco.org/ark:/1", "UNESCO (unesdoc.unesco.org)"),
    ("https://www.eltiempo.com/vida/educacion/x", "El Tiempo"),
    ("https://notmineducacion.gov.co/a", "notmineducacion.gov.co"),
    ("https://otro.example.org/a", "otro.example.org"),
])  # fmt: skip
def test_the_platform_is_the_site_name_and_a_subdomain_is_named(url, name):
    assert web.platform(url) == name


# --- La búsqueda ---------------------------------------------------------------------------------


def clients(post=None, fetch=None, tavily_key="tvly-x", brave_key=None):
    return web.WebClients(tavily_key=tavily_key, brave_key=brave_key, post=post or FakePost(tavily_answer()),
                          fetch=fetch or FakeFetch(brave_answer()), meter=CreditMeter())  # fmt: skip


def test_each_group_asks_tavily_only_for_its_own_domains():
    post = FakePost(tavily_answer())
    clients(post=post).search("web_press", "calidad", limit=20, timeout=5)
    [payload] = post.calls
    assert payload["include_domains"] == [s.domain for s in web.GROUPS["web_press"].sites]


def test_results_become_source_results_with_platform_snippet_and_date_and_no_known_access():
    post = FakePost(tavily_answer("https://www.mineducacion.gov.co/a", "https://www.icfes.gov.co/b"))
    page = clients(post=post).search("web_gov", "calidad", limit=20, timeout=5)
    assert (page.source, page.provider, page.total) == ("web_gov", "tavily", None)
    first = page.results[0]
    assert (first.source, first.source_id, first.rank) == ("web_gov", "https://www.mineducacion.gov.co/a", 1)
    assert first.venue == "Ministerio de Educación Nacional (MEN)"
    assert (first.snippet, first.published, first.year) == ("Fragmento.", "2021-03-04", 2021)
    assert first.access is Access.NOT_STATED  # R2: el buscador no dice nada del acceso
    assert (first.free_url, first.doi, first.authors) == (None, None, ())
    assert first.url == "https://www.mineducacion.gov.co/a"


def test_without_brave_an_exhausted_tavily_says_the_searches_come_back_on_the_first():
    fetch = FakeFetch(brave_answer("https://www.icfes.gov.co/x"))
    with pytest.raises(SourceQuotaExhausted) as exc:
        clients(post=FakePost(error=QUOTA), fetch=fetch).search("web_gov", "x", limit=5, timeout=5)
    assert str(exc.value) == web.MONTH_EXHAUSTED == "Se acabaron las búsquedas web de este mes; vuelven el 1.º"
    assert fetch.calls == []  # Brave inactivo: ni se intenta


def test_with_brave_an_exhausted_tavily_falls_back_to_brave():
    c = clients(post=FakePost(error=QUOTA), fetch=FakeFetch(brave_answer("https://www.icfes.gov.co/x")), brave_key="b")
    page = c.search("web_gov", "x", limit=5, timeout=5)
    assert page.provider == "brave"
    assert [r.source_id for r in page.results] == ["https://www.icfes.gov.co/x"]
    assert c.meter.totals() == {"brave": 1}


def test_when_both_are_exhausted_the_month_message_is_given():
    brave_quota = FetchError("http", 402, json.dumps({"error": {"code": "CREDIT_EXHAUSTED"}}).encode())
    c = clients(post=FakePost(error=QUOTA), fetch=FakeFetch(error=brave_quota), brave_key="b")
    with pytest.raises(SourceQuotaExhausted, match="vuelven el 1.º"):
        c.search("web_gov", "x", limit=5, timeout=5)


def test_other_tavily_errors_do_not_go_to_brave():
    fetch = FakeFetch(brave_answer())
    c = clients(post=FakePost(error=FetchError("http", 500, b"")), fetch=fetch, brave_key="b")
    with pytest.raises(SourceError, match="HTTP 500"):
        c.search("web_gov", "x", limit=5, timeout=5)
    assert fetch.calls == []


def test_only_brave_configured_uses_brave_and_none_configured_is_not_available():
    page = clients(tavily_key=None, brave_key="b", fetch=FakeFetch(brave_answer("https://semana.com/a"))).search(
        "web_press", "x", limit=5, timeout=5)  # fmt: skip
    assert page.provider == "brave"
    assert clients(tavily_key=None).configured is False
    with pytest.raises(SourceError):
        clients(tavily_key=None).search("web_press", "x", limit=5, timeout=5)


def test_the_credits_of_tavily_are_counted():
    c = clients(post=FakePost(tavily_answer(credits=1)))
    for key in web.GROUP_KEYS:
        c.search(key, "x", limit=5, timeout=5)
    assert c.meter.totals() == {"tavily": 3}
