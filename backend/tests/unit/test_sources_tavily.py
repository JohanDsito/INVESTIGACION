"""Cliente de Tavily (CLAUDE.md §21, tarea 1).

Sin red: respuestas inventadas con la forma de la documentación oficial (30 dic. 2026): ``results`` con
``title``, ``url``, ``content``, ``published_date``; ``usage.credits`` con ``include_usage``; errores 432
(límite del plan) y 433 (pago por uso) con ``{"detail": {"error": …}}``; 429 por minuto.
"""

import json

import pytest

from api.sources import tavily
from api.sources.http import FetchError
from api.sources.model import SourceError, SourceQuotaExhausted

KEY = "tvly-clave-de-prueba-0123456789"
DOMAINS = ("mineducacion.gov.co", "icfes.gov.co")


def hit(n=1, **over):
    base = {
        "title": f"Informe inventado {n} sobre la calidad de la educación",
        "url": f"https://www.mineducacion.gov.co/articulo-{n}.html",
        "content": "Un fragmento inventado del documento.",
        "score": 0.8,
        "published_date": "2024-05-01",
        "raw_content": "TEXTO COMPLETO QUE NUNCA SE PIDE",
    }
    base.update(over)
    return {k: v for k, v in base.items() if v is not None}


def answer(*hits, credits=1):
    body = {"query": "x", "results": list(hits), "response_time": 0.5}
    if credits is not None:
        body["usage"] = {"credits": credits}
    return json.dumps(body).encode()


class FakePost:
    def __init__(self, body=b"", error=None):
        self.body, self.error, self.calls = body, error, []

    def __call__(self, url, payload, headers, timeout):
        self.calls.append((url, payload, dict(headers), timeout))
        if self.error:
            raise self.error
        return self.body


def run(post, query="calidad de la educación", limit=20):
    return tavily.search(query, DOMAINS, post=post, api_key=KEY, limit=limit, timeout=7)


# --- La petición -----------------------------------------------------------------------------------


def test_the_request_is_a_basic_search_limited_to_the_domains_and_never_asks_for_full_text():
    post = FakePost(answer())
    run(post, limit=15)
    [(url, payload, headers, timeout)] = post.calls
    assert url == "https://api.tavily.com/search"
    assert timeout == 7
    assert payload["query"] == "calidad de la educación"
    assert payload["include_domains"] == list(DOMAINS)
    assert payload["max_results"] == 15
    # 1 crédito por búsqueda; auto_parameters podría pasarla a «advanced» (2 créditos)
    assert payload["search_depth"] == "basic"
    assert payload["auto_parameters"] is False
    # nunca el texto completo: ni raw_content, ni respuesta generada, ni imágenes
    assert payload["include_raw_content"] is False
    assert payload["include_answer"] is False
    assert payload["include_images"] is False
    assert payload["chunks_per_source"] == 1
    assert payload["include_published_date"] is True
    assert payload["include_usage"] is True


def test_the_key_goes_in_the_authorization_header_and_never_in_the_body_or_the_url():
    post = FakePost(answer())
    run(post)
    [(url, payload, headers, _)] = post.calls
    assert headers == {"Authorization": f"Bearer {KEY}"}
    assert KEY not in url
    assert KEY not in json.dumps(payload)


def test_extra_spaces_are_removed_and_an_empty_query_is_refused():
    post = FakePost(answer())
    run(post, query="  calidad   educación ")
    assert post.calls[0][1]["query"] == "calidad educación"
    with pytest.raises(ValueError):
        run(FakePost(answer()), query="   ")


@pytest.mark.parametrize("limit", [0, 21])
def test_the_limit_is_at_most_twenty(limit):
    with pytest.raises(ValueError):
        run(FakePost(answer()), limit=limit)


# --- La respuesta ----------------------------------------------------------------------------------


def test_each_result_keeps_title_link_snippet_and_date_but_never_the_full_text():
    page = run(FakePost(answer(hit(1), hit(2, published_date=None))))
    assert page.credits == 1
    first, second = page.hits
    assert (first.title, first.url, first.snippet, first.published) == (
        "Informe inventado 1 sobre la calidad de la educación",
        "https://www.mineducacion.gov.co/articulo-1.html",
        "Un fragmento inventado del documento.",
        "2024-05-01",
    )
    assert second.published is None
    assert not hasattr(first, "raw_content")
    assert "TEXTO COMPLETO" not in repr(page)


def test_the_snippet_is_cut_short_at_a_word_with_an_ellipsis():
    long = ("palabra " * 100).strip()
    page = run(FakePost(answer(hit(content=long))))
    snippet = page.hits[0].snippet
    assert len(snippet) <= tavily.SNIPPET_MAX + 1
    assert snippet.endswith("…")
    assert not snippet[:-1].endswith(" ")
    assert snippet[:-1].split()[-1] == "palabra"


def test_spaces_and_line_breaks_in_the_snippet_are_tidied():
    page = run(FakePost(answer(hit(content="  uno\n\n dos\t tres  "))))
    assert page.hits[0].snippet == "uno dos tres"


@pytest.mark.parametrize("raw, expected", [
    ("2024-05-01", "2024-05-01"),
    ("2024-05-01T10:20:00Z", "2024-05-01"),
    ("Wed, 01 May 2024 10:20:00 GMT", "2024-05-01"),
    ("hace 3 días", None),
    ("2024-13-45", None),
    (20240501, None),
])  # fmt: skip
def test_the_date_is_kept_only_if_it_is_a_real_date(raw, expected):
    page = run(FakePost(answer(hit(published_date=raw))))
    assert page.hits[0].published == expected


def test_results_without_a_web_link_are_dropped():
    page = run(FakePost(answer(hit(1, url="javascript:alert(1)"), hit(2, url=None), hit(3))))
    assert [h.url for h in page.hits] == ["https://www.mineducacion.gov.co/articulo-3.html"]


def test_credits_come_from_the_answer_and_count_one_if_the_answer_does_not_say():
    assert run(FakePost(answer(credits=2))).credits == 2
    assert run(FakePost(answer(credits=None))).credits == 1


def test_an_answer_that_cannot_be_read_is_an_error_in_spanish():
    for body in (b"no es json", b'{"results": "no es lista"}', b"[]"):
        with pytest.raises(SourceError, match="Tavily devolvió una respuesta que no se entiende"):
            run(FakePost(body))


# --- Errores ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("status", [432, 433])
def test_the_plan_or_paygo_limit_is_a_quota_error(status):
    body = json.dumps({"detail": {"error": "This request exceeds your plan's set usage limit."}}).encode()
    with pytest.raises(SourceQuotaExhausted):
        run(FakePost(error=FetchError("http", status, body)))


def test_a_per_minute_limit_is_not_the_monthly_quota():
    with pytest.raises(SourceError, match="espera un minuto") as exc:
        run(FakePost(error=FetchError("http", 429, b"{}")))
    assert not isinstance(exc.value, SourceQuotaExhausted)


@pytest.mark.parametrize("error, text", [
    (FetchError("http", 401, b"{}"), "rechazó la clave"),
    (FetchError("http", 500, b"{}"), "HTTP 500"),
    (FetchError("timeout"), "no respondió a tiempo"),
    (FetchError("network"), "No se pudo conectar con Tavily"),
])  # fmt: skip
def test_other_errors_have_a_message_in_spanish_without_the_key(error, text):
    with pytest.raises(SourceError, match=text) as exc:
        run(FakePost(error=error))
    assert KEY not in str(exc.value)


def test_a_timeout_counts_one_credit_because_tavily_may_have_charged_it():
    meter = tavily.CreditMeter()
    with pytest.raises(SourceError):
        tavily.search("x", DOMAINS, post=FakePost(error=FetchError("timeout")), api_key=KEY, limit=5, timeout=1,
                      meter=meter)  # fmt: skip
    assert meter.totals() == {"tavily": 1}


def test_the_meter_adds_the_credits_of_each_search_and_nothing_for_refused_ones():
    meter = tavily.CreditMeter()
    tavily.search("x", DOMAINS, post=FakePost(answer(credits=1)), api_key=KEY, limit=5, timeout=1, meter=meter)
    tavily.search("y", DOMAINS, post=FakePost(answer(credits=2)), api_key=KEY, limit=5, timeout=1, meter=meter)
    for status in (401, 429, 432):
        with pytest.raises(SourceError):
            tavily.search("z", DOMAINS, post=FakePost(error=FetchError("http", status, b"{}")), api_key=KEY,
                          limit=5, timeout=1, meter=meter)  # fmt: skip
    assert meter.totals() == {"tavily": 3}


# --- Uso oficial (GET /usage) ----------------------------------------------------------------------


def usage_body(plan_usage=150, plan_limit=1000, key_usage=150, key_limit=None):
    return json.dumps({"key": {"usage": key_usage, "limit": key_limit},
                       "account": {"current_plan": "Researcher", "plan_usage": plan_usage, "plan_limit": plan_limit,
                                   "paygo_usage": 0, "paygo_limit": 0}}).encode()  # fmt: skip


class FakeFetch:
    def __init__(self, body=b"", error=None):
        self.body, self.error, self.calls = body, error, []

    def __call__(self, url, headers, timeout):
        self.calls.append((url, dict(headers), timeout))
        if self.error:
            raise self.error
        return self.body


def test_usage_reads_the_plan_usage_and_limit_of_the_account():
    fetch = FakeFetch(usage_body(plan_usage=150, plan_limit=1000))
    usage = tavily.account_usage(fetch=fetch, api_key=KEY, timeout=5)
    assert (usage.used, usage.limit) == (150, 1000)
    [(url, headers, _)] = fetch.calls
    assert url == "https://api.tavily.com/usage"
    assert headers == {"Authorization": f"Bearer {KEY}"}


def test_usage_without_a_plan_limit_uses_the_key_limit_or_none():
    assert tavily.account_usage(fetch=FakeFetch(usage_body(plan_limit=None, key_limit=500)), api_key=KEY,
                                timeout=5).limit == 500  # fmt: skip
    assert tavily.account_usage(fetch=FakeFetch(usage_body(plan_limit=None)), api_key=KEY, timeout=5).limit is None


@pytest.mark.parametrize("fetch", [
    FakeFetch(error=FetchError("timeout")),
    FakeFetch(error=FetchError("http", 429, b"{}")),
    FakeFetch(b"no es json"),
    FakeFetch(b'{"account": {"plan_usage": "mucho"}}'),
])  # fmt: skip
def test_usage_that_fails_gives_none_so_the_system_count_is_used(fetch):
    assert tavily.account_usage(fetch=fetch, api_key=KEY, timeout=5) is None


def test_a_closed_meter_ignores_late_answers():
    meter = tavily.CreditMeter()
    meter.add("tavily", 2)
    assert meter.close() == {"tavily": 2}
    meter.add("tavily", 1)
    assert meter.totals() == {"tavily": 2}
