"""Cliente de LA Referencia (CLAUDE.md §18; verificado en la tarea 0, 27 dic. 2026).

- ``GET https://buscador.lareferencia.info/api/v1/search?lookfor=…&limit=…&page=1&field[]=…`` (VuFind 11),
  sin clave. Sin ``robots.txt`` (404) ni condiciones de la API publicadas.
- **Consultas moderadas** (decisión del 27 dic. 2026): una por búsqueda y por página, con el User-Agent
  del sistema (``http.USER_AGENT``) y sin reintentos.
- **Bloqueo:** el sitio enlaza una página de protección frente a bots. Si responde 403 o 429, o una
  página web en vez de datos, se lanza :class:`SourceBlocked` y **no se intenta esquivar**: la interfaz
  ofrece buscar a mano (``manual_search_url``) y se avisa al desarrollador.
- **Acceso** (aprobado el 27 dic. 2026), de ``rawData.eu_rights_str_mv``: solo ``openAccess`` → «Versión
  gratuita legal» (copia en el repositorio de la universidad); embargado, restringido o cerrado → «Sin
  copia gratuita conocida»; sin dato, con un valor desconocido o con dos que se contradicen → «Acceso no
  indicado por la fuente».
"""

from __future__ import annotations

import json
import re
from urllib.parse import quote, urlencode

from api.sources.http import Fetch, FetchError
from api.sources.http import fetch as default_fetch
from api.sources.model import (
    Access, Copy, SourceBlocked, SourcePage, SourceResult, SourceError, clean_text, host_of, normalize_doi, web_url,
)  # fmt: skip

ENDPOINT = "https://buscador.lareferencia.info/api/v1/search"
RECORD_URL = "https://buscador.lareferencia.info/Record/{}"
MANUAL_URL = "https://buscador.lareferencia.info/Search/Results"
MAX_LIMIT = 100
MAX_AUTHORS = 10
FIELDS = ("id", "title", "primaryAuthors", "publicationDates", "institutions", "formats", "languages", "urls", "rawData")

_OPEN = "openAccess"
_NOT_OPEN = {"embargoedAccess", "restrictedAccess", "closedAccess"}
_LANGUAGES = {"spa": "es", "eng": "en", "por": "pt", "fra": "fr", "fre": "fr"}
_YEAR = re.compile(r"(\d{4})")
_DOI_IN_TEXT = re.compile(r"doi\.org/(10\.\d{4,9}/\S+)", re.IGNORECASE)
_BLOCKED = (
    "LA Referencia rechazó la consulta del sistema (HTTP {}): puede ser su protección contra programas, "
    "y no se intenta esquivar. Busca a mano en LA Referencia."
)
_BOT_PAGE = (
    "LA Referencia respondió con una página web en vez de datos: puede ser una verificación de que no eres "
    "un robot, y no se intenta esquivar. Busca a mano en LA Referencia."
)


def manual_search_url(query: str) -> str:
    """La misma búsqueda en el sitio de LA Referencia, para abrirla el investigador en su navegador."""
    return f"{MANUAL_URL}?{urlencode({'lookfor': ' '.join(query.split())})}"


def search(query: str, *, fetch: Fetch = default_fetch, limit: int, timeout: float) -> SourcePage:
    text = " ".join(query.split())
    if not text:
        raise ValueError("La búsqueda está vacía.")
    if not 1 <= limit <= MAX_LIMIT:
        raise ValueError(f"limit debe estar entre 1 y {MAX_LIMIT}.")
    params = [("lookfor", text), ("limit", limit), ("page", 1)] + [("field[]", f) for f in FIELDS]
    try:
        body = fetch(f"{ENDPOINT}?{urlencode(params)}", {}, timeout)
    except FetchError as exc:
        if exc.kind == "http" and exc.status in (403, 429):
            raise SourceBlocked(_BLOCKED.format(exc.status)) from None
        raise SourceError(_message(exc)) from None
    if body.lstrip()[:1] == b"<":
        raise SourceBlocked(_BOT_PAGE)
    try:
        data = json.loads(body)
        if data.get("status") != "OK":
            raise ValueError
        records = data.get("records", [])
        if not isinstance(records, list):
            raise TypeError
    except (ValueError, TypeError, AttributeError):
        raise SourceError("LA Referencia devolvió una respuesta que no se entiende.") from None
    total = data.get("resultCount")
    total = total if isinstance(total, int) and not isinstance(total, bool) else None
    records = [r for r in records if isinstance(r, dict)][:limit]
    return SourcePage("lareferencia", total, tuple(_result(r, i) for i, r in enumerate(records, start=1)))


def _message(exc: FetchError) -> str:
    if exc.kind == "timeout":
        return "LA Referencia no respondió a tiempo."
    if exc.kind == "network":
        return "No se pudo conectar con LA Referencia."
    return f"LA Referencia respondió con un error (HTTP {exc.status})."


def _texts(value: object) -> list[str]:
    items = value if isinstance(value, list) else [value]
    return [t for item in items if (t := clean_text(item))]


def _access(raw: dict) -> Access:
    values = set(_texts(raw.get("eu_rights_str_mv")))
    if values == {_OPEN}:
        return Access.LEGAL_FREE_COPY
    if values and values <= _NOT_OPEN:
        return Access.NO_KNOWN_FREE_COPY
    return Access.NOT_STATED


def _doi(raw: dict) -> str | None:
    for value in _texts(raw.get("identifier_str_mv")):
        if doi := normalize_doi(value):
            return doi
        if match := _DOI_IN_TEXT.search(value):
            return normalize_doi(match.group(1))
    return None


def _links(record: dict) -> tuple[list[str], str | None]:
    """Enlaces del registro sin repetir, y el primer DOI que haya entre ellos. Un enlace a doi.org no
    cuenta como copia: ya se muestra como DOI y no es necesariamente una copia abierta."""
    links: list[str] = []
    doi = None
    urls = record.get("urls")
    for item in urls if isinstance(urls, list) else []:
        link = web_url(item.get("url") if isinstance(item, dict) else item)
        if not link:
            continue
        if link_doi := normalize_doi(link):
            doi = doi or link_doi
        elif link not in links:
            links.append(link)
    return links, doi


def _result(record: dict, rank: int) -> SourceResult:
    raw = record.get("rawData") if isinstance(record.get("rawData"), dict) else {}
    raw_id = record.get("id") if isinstance(record.get("id"), str) else ""
    authors = _texts(record.get("primaryAuthors")) or _texts(raw.get("author"))
    dates = _texts(record.get("publicationDates"))
    year = _YEAR.search(dates[0]) if dates else None
    institutions = _texts(record.get("institutions"))
    country = clean_text(raw.get("network_name_str"))
    venue = None
    if institutions:
        venue = f"{institutions[0]} ({country})" if country else institutions[0]
    formats = _texts(record.get("formats"))
    languages = _texts(record.get("languages"))
    access = _access(raw)
    links, link_doi = _links(record)
    if access is not Access.LEGAL_FREE_COPY:
        links = []
    return SourceResult(
        source="lareferencia",
        source_id=raw_id,
        rank=rank,
        title=clean_text(record.get("title")),
        authors=tuple(authors[:MAX_AUTHORS]),
        more_authors=max(0, len(authors) - MAX_AUTHORS),
        year=int(year.group(1)) if year else None,
        venue=venue,
        doc_type=formats[0] if formats else None,
        language=_LANGUAGES.get(languages[0], languages[0]) if languages else None,
        doi=_doi(raw) or link_doi,
        access=access,
        url=RECORD_URL.format(quote(raw_id, safe="")) if raw_id else None,
        free_url=links[0] if links else None,
        other_copies=tuple(Copy(url=u, host=host_of(u), name=None, version=None) for u in links[1:]),
    )
