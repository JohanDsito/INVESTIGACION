"""Cliente de Brave Search, respaldo de Tavily (CLAUDE.md §21, tarea 1; documentación oficial leída el 30 dic. 2026).

**Inactivo mientras no exista ``BRAVE_API_KEY``** (decisión del 30 dic. 2026: la cuenta no se crea todavía).

- ``GET https://api.search.brave.com/res/v1/web/search?q=…&count=…`` con la clave en
  ``X-Subscription-Token``. ``count`` hasta 20.
- No tiene ``include_domains``: los sitios van con el operador ``site:`` dentro de la consulta
  («tema (site:a OR site:b)»). **No verificado** cuántos ``site:`` acepta una consulta ni su largo
  máximo: se mide cuando se active.
- Sus condiciones (cláusula 3(b)(i)) prohíben guardar los resultados salvo de forma temporal: se muestran y
  no se guardan. **Pendiente al activarlo** (cláusula 4(c)): cada usuario final debe aceptar unas
  condiciones de uso escritas; la web debe pedirlo la primera vez (CLAUDE.md §21).
- Cupo agotado: 429 ``QUOTA_LIMITED`` (mes) o 402 ``CREDIT_EXHAUSTED`` / ``USAGE_LIMIT_EXCEEDED`` →
  :class:`SourceQuotaExhausted`. 429 ``RATE_LIMITED`` es el límite por segundo.
"""

from __future__ import annotations

import html
import json
import re
from urllib.parse import urlencode

from api.sources.http import Fetch, FetchError
from api.sources.model import SourceError, SourceQuotaExhausted, clean_text, web_url
from api.sources.tavily import CreditMeter, WebAnswer, WebHit, parse_date, short_snippet

ENDPOINT = "https://api.search.brave.com/res/v1/web/search"
MAX_RESULTS = 20
QUOTA_CODES = {"QUOTA_LIMITED", "CREDIT_EXHAUSTED", "USAGE_LIMIT_EXCEEDED"}
QUOTA_MESSAGE = "Brave: se acabó el cupo de búsquedas web de este mes."

_TAG = re.compile(r"<[^>]+>")


def build_query(text: str, domains: tuple[str, ...]) -> str:
    sites = " OR ".join(f"site:{d}" for d in domains)
    return f"{text} ({sites})" if sites else text


def search(
    query: str,
    domains: tuple[str, ...],
    *,
    fetch: Fetch,
    api_key: str,
    limit: int,
    timeout: float,
    meter: CreditMeter | None = None,
) -> WebAnswer:
    text = " ".join(query.split())
    if not text:
        raise ValueError("La búsqueda está vacía.")
    if not 1 <= limit <= MAX_RESULTS:
        raise ValueError(f"limit debe estar entre 1 y {MAX_RESULTS}.")
    params = {"q": build_query(text, domains), "count": limit}
    try:
        body = fetch(f"{ENDPOINT}?{urlencode(params)}", {"X-Subscription-Token": api_key}, timeout)
    except FetchError as exc:
        if exc.kind == "http" and _is_quota(exc):
            raise SourceQuotaExhausted(QUOTA_MESSAGE) from None
        raise SourceError(_message(exc)) from None
    try:
        data = json.loads(body)
        results = (data.get("web") or {}).get("results") or []
        if not isinstance(results, list):
            raise TypeError
    except (ValueError, AttributeError, TypeError):
        raise SourceError("Brave devolvió una respuesta que no se entiende.") from None
    if meter is not None:
        meter.add("brave", 1)
    hits = tuple(h for item in results[:limit] if isinstance(item, dict) and (h := _hit(item)))
    return WebAnswer(hits, 1)


def _code(exc: FetchError) -> str | None:
    try:
        error = json.loads(exc.body).get("error") or {}
        return error.get("code") if isinstance(error, dict) else None
    except (ValueError, AttributeError):
        return None


def _is_quota(exc: FetchError) -> bool:
    return exc.status in (402, 429) and _code(exc) in QUOTA_CODES


def _message(exc: FetchError) -> str:
    if exc.kind == "timeout":
        return "Brave no respondió a tiempo."
    if exc.kind == "network":
        return "No se pudo conectar con Brave."
    if exc.status in (401, 403):
        return "Brave rechazó la clave del servidor: avisa al desarrollador."
    if exc.status == 429:
        return "Brave recibió demasiadas búsquedas seguidas: espera unos segundos y vuelve a intentarlo."
    return f"Brave respondió con un error (HTTP {exc.status})."


def _plain(raw: object) -> str | None:
    return clean_text(html.unescape(_TAG.sub("", raw))) if isinstance(raw, str) else None


def _hit(item: dict) -> WebHit | None:
    url = web_url(item.get("url"))
    if url is None:
        return None
    return WebHit(
        title=_plain(item.get("title")),
        url=url,
        snippet=short_snippet(_plain(item.get("description"))),
        published=parse_date(item.get("page_age")),
    )
