"""Cliente de Brave Search, respaldo de Tavily (CLAUDE.md §21, tarea 1). Inactivo sin ``BRAVE_API_KEY``.

Sin red: respuestas con la forma de la documentación oficial (30 dic. 2026): ``web.results`` con
``title``, ``url``, ``description`` (con etiquetas ``<strong>``) y ``page_age``; cupo agotado con 429
``QUOTA_LIMITED`` o 402 ``CREDIT_EXHAUSTED``; límite por segundo con 429 ``RATE_LIMITED``.
"""

import json
from urllib.parse import parse_qs, urlsplit

import pytest

from api.sources import brave
from api.sources.http import FetchError
from api.sources.model import SourceError, SourceQuotaExhausted
from api.sources.tavily import CreditMeter

KEY = "brave-clave-de-prueba-0123456789"
DOMAINS = ("mineducacion.gov.co", "icfes.gov.co")


def result(n=1, **over):
    base = {"title": f"Resolución <strong>inventada</strong> {n}", "url": f"https://www.icfes.gov.co/doc-{n}",
            "description": "Texto con <strong>calidad</strong> &amp; algo más.", "page_age": "2023-02-10T00:00:00"}  # fmt: skip
    base.update(over)
    return {k: v for k, v in base.items() if v is not None}


def answer(*results):
    return json.dumps({"type": "search", "web": {"type": "search", "results": list(results)}}).encode()


def error_body(code):
    return json.dumps({"type": "ErrorResponse", "error": {"code": code, "status": 429, "detail": "x"}}).encode()


class FakeFetch:
    def __init__(self, body=b"", error=None):
        self.body, self.error, self.calls = body, error, []

    def __call__(self, url, headers, timeout):
        self.calls.append((url, dict(headers), timeout))
        if self.error:
            raise self.error
        return self.body


def run(fetch, query="calidad de la educación", limit=20, meter=None):
    return brave.search(query, DOMAINS, fetch=fetch, api_key=KEY, limit=limit, timeout=7, meter=meter)


def test_the_query_restricts_to_the_domains_with_site_operators_and_the_key_goes_in_its_header():
    fetch = FakeFetch(answer())
    run(fetch, limit=12)
    [(url, headers, timeout)] = fetch.calls
    parts = urlsplit(url)
    assert (parts.scheme, parts.netloc, parts.path) == ("https", "api.search.brave.com", "/res/v1/web/search")
    params = parse_qs(parts.query)
    assert params["q"] == ["calidad de la educación (site:mineducacion.gov.co OR site:icfes.gov.co)"]
    assert params["count"] == ["12"]
    assert headers == {"X-Subscription-Token": KEY}
    assert KEY not in url
    assert timeout == 7


def test_results_lose_their_html_and_keep_a_short_snippet_and_the_date():
    page = run(FakeFetch(answer(result(1), result(2, page_age=None, description=None))))
    first, second = page.hits
    assert first.title == "Resolución inventada 1"
    assert first.snippet == "Texto con calidad & algo más."
    assert first.published == "2023-02-10"
    assert (second.snippet, second.published) == (None, None)


def test_results_without_a_web_link_are_dropped():
    page = run(FakeFetch(answer(result(1, url="ftp://x/y"), result(2))))
    assert [h.url for h in page.hits] == ["https://www.icfes.gov.co/doc-2"]


def test_an_answer_without_web_results_is_an_empty_page():
    assert run(FakeFetch(json.dumps({"type": "search"}).encode())).hits == ()


def test_each_answered_request_counts_one_search():
    meter = CreditMeter()
    run(FakeFetch(answer(result())), meter=meter)
    run(FakeFetch(answer()), meter=meter)
    with pytest.raises(SourceError):
        run(FakeFetch(error=FetchError("http", 500, b"{}")), meter=meter)
    assert meter.totals() == {"brave": 2}


@pytest.mark.parametrize("status, code", [(429, "QUOTA_LIMITED"), (402, "CREDIT_EXHAUSTED"), (402, "USAGE_LIMIT_EXCEEDED")])
def test_monthly_quota_or_credits_exhausted_is_a_quota_error(status, code):
    with pytest.raises(SourceQuotaExhausted):
        run(FakeFetch(error=FetchError("http", status, error_body(code))))


def test_the_per_second_limit_is_not_the_monthly_quota():
    with pytest.raises(SourceError, match="espera unos segundos") as exc:
        run(FakeFetch(error=FetchError("http", 429, error_body("RATE_LIMITED"))))
    assert not isinstance(exc.value, SourceQuotaExhausted)


@pytest.mark.parametrize("error, text", [
    (FetchError("http", 401, b"{}"), "rechazó la clave"),
    (FetchError("timeout"), "no respondió a tiempo"),
    (FetchError("network"), "No se pudo conectar con Brave"),
    (FetchError("http", 503, b"{}"), "HTTP 503"),
])  # fmt: skip
def test_other_errors_have_a_message_in_spanish(error, text):
    with pytest.raises(SourceError, match=text) as exc:
        run(FakeFetch(error=error))
    assert KEY not in str(exc.value)


def test_an_answer_that_cannot_be_read_is_an_error():
    with pytest.raises(SourceError, match="Brave devolvió una respuesta que no se entiende"):
        run(FakeFetch(b"no es json"))
