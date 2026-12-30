"""Cliente de Tavily, buscador web (CLAUDE.md §21, tarea 1; documentación oficial leída el 30 dic. 2026).

- ``POST https://api.tavily.com/search`` con la clave en ``Authorization: Bearer …`` (nunca en la dirección,
  el cuerpo ni los registros).
- **Búsqueda básica, 1 crédito**: ``search_depth = basic`` y ``auto_parameters = false`` (con
  ``auto_parameters`` gasta 2 créditos y puede pasar sola a «advanced»). ``include_domains`` admite hasta
  300 dominios; ``max_results``, hasta 20.
- **Nunca el texto completo** (decisión del 30 dic. 2026): sin ``raw_content`` ni ``/extract``, en ningún
  sitio; tampoco respuesta generada ni imágenes. Se pide un solo fragmento por página
  (``chunks_per_source = 1``, unos 500 caracteres) y se recorta a :data:`SNIPPET_MAX`.
- Las condiciones de Tavily no dan un derecho expreso a guardar los resultados: se muestran y no se
  guardan. Solo se cuentan los créditos gastados (:class:`CreditMeter`, sin la consulta).
- Errores: 432 (límite del plan) y 433 (límite del pago por uso) → :class:`SourceQuotaExhausted`; 429 es el
  límite por minuto (100 en el plan gratis), no el del mes.
- Uso oficial: ``GET https://api.tavily.com/usage`` (``account.plan_usage`` y ``account.plan_limit``; máximo
  10 consultas cada 10 minutos). La documentación no dice si cuesta créditos ni cuándo empieza el ciclo.
"""

from __future__ import annotations

import json
import re
import threading
from dataclasses import dataclass
from datetime import date
from email.utils import parsedate_to_datetime

from api.sources.http import Fetch, FetchError, Post
from api.sources.model import SourceError, SourceQuotaExhausted, clean_text, web_url

SEARCH_URL = "https://api.tavily.com/search"
USAGE_URL = "https://api.tavily.com/usage"
MAX_RESULTS = 20
SNIPPET_MAX = 300
QUOTA_STATUSES = (432, 433)
QUOTA_MESSAGE = "Tavily: se acabó el cupo de búsquedas web de este mes."


@dataclass(frozen=True)
class WebHit:
    """Un resultado de un buscador web: lo único que se muestra (y nunca se guarda)."""

    title: str | None
    url: str
    snippet: str | None
    published: str | None  # «AAAA-MM-DD»


@dataclass(frozen=True)
class WebAnswer:
    hits: tuple[WebHit, ...]
    credits: int  # créditos que dice haber gastado el buscador


@dataclass(frozen=True)
class AccountUsage:
    used: int  # créditos usados en el ciclo actual, según Tavily
    limit: int | None  # créditos del plan (None si Tavily no lo dice)


class CreditMeter:
    """Créditos gastados en una petición de la API, por buscador. Seguro entre hilos; sin la consulta."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._totals: dict[str, int] = {}
        self._closed = False

    def add(self, provider: str, credits: int) -> None:
        if credits <= 0:
            return
        with self._lock:
            if not self._closed:  # lo que llega después de cerrar ya se contó (1 por consulta sin respuesta)
                self._totals[provider] = self._totals.get(provider, 0) + credits

    def totals(self) -> dict[str, int]:
        with self._lock:
            return dict(self._totals)

    def close(self) -> dict[str, int]:
        """Cierra el contador (para guardarlo) y devuelve los totales."""
        with self._lock:
            self._closed = True
            return dict(self._totals)


def search(
    query: str,
    domains: tuple[str, ...],
    *,
    post: Post,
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
    payload = {
        "query": text,
        "search_depth": "basic",
        "auto_parameters": False,
        "topic": "general",
        "max_results": limit,
        "include_domains": list(domains),
        "chunks_per_source": 1,
        "include_raw_content": False,
        "include_answer": False,
        "include_images": False,
        "include_favicon": False,
        "include_published_date": True,
        "include_usage": True,
    }
    try:
        body = post(SEARCH_URL, payload, {"Authorization": f"Bearer {api_key}"}, timeout)
    except FetchError as exc:
        if exc.kind == "timeout" and meter is not None:
            meter.add("tavily", 1)  # la petición pudo llegar y cobrarse: mejor contar de más que de menos
        if exc.kind == "http" and exc.status in QUOTA_STATUSES:
            raise SourceQuotaExhausted(QUOTA_MESSAGE) from None
        raise SourceError(_message(exc)) from None
    try:
        data = json.loads(body)
        results = data["results"]
        if not isinstance(results, list):
            raise TypeError
    except (ValueError, KeyError, TypeError):
        raise SourceError("Tavily devolvió una respuesta que no se entiende.") from None
    credits = _credits(data.get("usage"))
    if meter is not None:
        meter.add("tavily", credits)
    hits = tuple(h for item in results[:limit] if isinstance(item, dict) and (h := _hit(item)))
    return WebAnswer(hits, credits)


def account_usage(*, fetch: Fetch, api_key: str, timeout: float) -> AccountUsage | None:
    """Uso oficial de la cuenta (``GET /usage``); ``None`` si no responde o no se entiende."""
    try:
        data = json.loads(fetch(USAGE_URL, {"Authorization": f"Bearer {api_key}"}, timeout))
        account = data.get("account") or {}
        key = data.get("key") or {}
        used = account.get("plan_usage")
        if not _is_int(used):
            return None
        limit = account.get("plan_limit")
        if not _is_int(limit):
            limit = key.get("limit") if _is_int(key.get("limit")) else None
        return AccountUsage(used, limit)
    except (FetchError, ValueError, AttributeError, TypeError):
        return None


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _credits(usage: object) -> int:
    value = usage.get("credits") if isinstance(usage, dict) else None
    return value if _is_int(value) else 1  # sin dato: una búsqueda básica cuesta 1 crédito


def _message(exc: FetchError) -> str:
    if exc.kind == "timeout":
        return "Tavily no respondió a tiempo."
    if exc.kind == "network":
        return "No se pudo conectar con Tavily."
    if exc.status in (401, 403):
        return "Tavily rechazó la clave del servidor: avisa al desarrollador."
    if exc.status == 429:
        return "Tavily recibió demasiadas búsquedas seguidas: espera un minuto y vuelve a intentarlo."
    return f"Tavily respondió con un error (HTTP {exc.status})."


def short_snippet(raw: object, limit: int = SNIPPET_MAX) -> str | None:
    text = clean_text(raw)
    if text is None or len(text) <= limit:
        return text
    cut = text[:limit]
    if not text[limit].isspace() and " " in cut:
        cut = cut[: cut.rindex(" ")]
    return cut.rstrip(" ,;:.") + "…"


_ISO = re.compile(r"^(\d{4}-\d{2}-\d{2})")


def parse_date(raw: object) -> str | None:
    """«AAAA-MM-DD» si es una fecha real (ISO o del estilo «Wed, 01 May 2024 …»); si no, ``None``."""
    if not isinstance(raw, str):
        return None
    value = raw.strip()
    if match := _ISO.match(value):
        try:
            return date.fromisoformat(match.group(1)).isoformat()
        except ValueError:
            return None
    try:
        return parsedate_to_datetime(value).date().isoformat()
    except (TypeError, ValueError, IndexError):
        return None


def _hit(item: dict) -> WebHit | None:
    url = web_url(item.get("url"))
    if url is None:
        return None
    return WebHit(
        title=clean_text(item.get("title")),
        url=url,
        snippet=short_snippet(item.get("content")),
        published=parse_date(item.get("published_date")),
    )
