"""Cliente de OpenAlex (CLAUDE.md §17; verificado en la tarea 0, 27 dic. 2026).

- ``GET https://api.openalex.org/works?search=…&per_page=…&select=…``; orden por relevancia.
- La clave (``OPENALEX_API_KEY``) va en ``Authorization: Bearer``, nunca en la dirección. Sin clave
  OpenAlex responde igual, pero con 0,10 USD al día compartidos por toda la IP; con la clave gratis,
  1 USD al día propio. Cada búsqueda cuesta 0,001 USD (unas 1.000 al día).
- Datos CC0 («Data from OpenAlex (openalex.org), CC0»).
"""

from __future__ import annotations

import json
from urllib.parse import urlencode

from api.sources.http import Fetch, FetchError
from api.sources.http import fetch as default_fetch
from api.sources.model import Access, SourcePage, SourceResult, SourceError, clean_text, normalize_doi, web_url

ENDPOINT = "https://api.openalex.org/works"
MAX_PER_PAGE = 100
MAX_AUTHORS = 10
FIELDS = (
    "id", "doi", "display_name", "publication_year", "type", "language", "authorships",
    "primary_location", "open_access", "best_oa_location",
)  # fmt: skip

# oa_status (help.openalex.org/data/works/open-access): gold, diamond, hybrid y bronze están gratis en
# la editorial; green es una copia abierta en un repositorio; closed, «todo lo demás».
_FREE_AT_PUBLISHER = {"gold", "diamond", "hybrid", "bronze"}


def search(query: str, *, fetch: Fetch = default_fetch, api_key: str | None, limit: int, timeout: float) -> SourcePage:
    text = " ".join(query.split())
    if not text:
        raise ValueError("La búsqueda está vacía.")
    if not 1 <= limit <= MAX_PER_PAGE:
        raise ValueError(f"limit debe estar entre 1 y {MAX_PER_PAGE}.")
    url = f"{ENDPOINT}?{urlencode({'search': text, 'per_page': limit, 'select': ','.join(FIELDS)})}"
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    try:
        body = fetch(url, headers, timeout)
    except FetchError as exc:
        raise SourceError(_message(exc)) from None
    try:
        data = json.loads(body)
        works = data["results"]
        total = data.get("meta", {}).get("count")
        if not isinstance(works, list):
            raise TypeError
    except (ValueError, KeyError, TypeError, AttributeError):
        raise SourceError("OpenAlex devolvió una respuesta que no se entiende.") from None
    results = tuple(_result(w, i) for i, w in enumerate((w for w in works if isinstance(w, dict)), start=1))
    return SourcePage("openalex", total if isinstance(total, int) else None, results)


def _message(exc: FetchError) -> str:
    if exc.kind == "timeout":
        return "OpenAlex no respondió a tiempo."
    if exc.kind == "network":
        return "No se pudo conectar con OpenAlex."
    if exc.status == 429:
        reason = _reason(exc.body)
        if reason == "requests_per_second":
            return "OpenAlex recibió demasiadas consultas seguidas: espera unos segundos y repite la búsqueda."
        return "OpenAlex alcanzó su límite de uso de hoy: prueba de nuevo mañana."
    if exc.status in (401, 403):
        return "OpenAlex rechazó la clave: revisa que OPENALEX_API_KEY esté bien copiada y activada."
    return f"OpenAlex respondió con un error (HTTP {exc.status})."


def _reason(body: bytes) -> str | None:
    try:
        value = json.loads(body).get("reason")
    except (ValueError, AttributeError):
        return None
    return value if isinstance(value, str) else None


def _dict(value: object) -> dict:
    return value if isinstance(value, dict) else {}


def _result(work: dict, rank: int) -> SourceResult:
    primary = _dict(work.get("primary_location"))
    oa = _dict(work.get("open_access"))
    best = _dict(work.get("best_oa_location"))
    names = [
        name
        for a in (work.get("authorships") or [])
        if isinstance(a, dict) and (name := clean_text(_dict(a.get("author")).get("display_name")))
    ]
    doi = normalize_doi(work.get("doi") if isinstance(work.get("doi"), str) else None)
    status = oa.get("oa_status")
    if oa.get("is_oa") is True and status in _FREE_AT_PUBLISHER:
        access = Access.FREE
    elif oa.get("is_oa") is True:  # green, o un estado nuevo que no se conoce: hay copia, sin afirmar más
        access = Access.LEGAL_FREE_COPY
    else:
        access = Access.NO_KNOWN_FREE_COPY
    free_url = None
    if access is not Access.NO_KNOWN_FREE_COPY:
        free_url = web_url(oa.get("oa_url")) or web_url(best.get("pdf_url")) or web_url(best.get("landing_page_url"))
    year = work.get("publication_year")
    raw_id = work.get("id") if isinstance(work.get("id"), str) else ""
    return SourceResult(
        source="openalex",
        source_id=raw_id.rsplit("/", 1)[-1],
        rank=rank,
        title=clean_text(work.get("display_name")),
        authors=tuple(names[:MAX_AUTHORS]),
        more_authors=max(0, len(names) - MAX_AUTHORS),
        year=year if isinstance(year, int) else None,
        venue=clean_text(_dict(primary.get("source")).get("display_name")),
        doc_type=clean_text(work.get("type")),
        language=clean_text(work.get("language")),
        doi=doi,
        access=access,
        url=web_url(primary.get("landing_page_url")) or (f"https://doi.org/{doi}" if doi else None),
        free_url=free_url,
    )
