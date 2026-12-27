"""Cliente del Banco Mundial, Documents & Reports (CLAUDE.md §17; verificado en la tarea 0, 27 dic. 2026).

- ``GET https://search.worldbank.org/api/v3/wds?format=json&qterm=…&rows=…&os=0``, sin clave.
- Las palabras van en Y y **no ignora las tildes** («educación» ≠ «educacion»): la consulta se envía
  tal como se escribió.
- ``documents`` es un objeto con claves ``D<id>`` (y a veces ``facets``); los campos de varios valores
  son objetos ``{"0": …}``. No hay esquema publicado: se lee con cuidado.
- Documentos públicos → acceso «Gratis». El sistema solo muestra metadatos y enlaza al sitio.
"""

from __future__ import annotations

import json
import re
from urllib.parse import urlencode

from api.sources.http import Fetch, FetchError
from api.sources.http import fetch as default_fetch
from api.sources.model import Access, SourcePage, SourceResult, SourceError, clean_text, web_url

ENDPOINT = "https://search.worldbank.org/api/v3/wds"
MAX_ROWS = 100  # la API acepta 500 (comprobado); la bandeja no necesita tantos
FIELDS = ("id", "display_title", "docdt", "docty", "count", "lang", "pdfurl", "url", "authr")
VENUE = "Banco Mundial"
_YEAR = re.compile(r"^(\d{4})-\d{2}-\d{2}")


def search(query: str, *, fetch: Fetch = default_fetch, limit: int, timeout: float) -> SourcePage:
    text = " ".join(query.split())
    if not text:
        raise ValueError("La búsqueda está vacía.")
    if not 1 <= limit <= MAX_ROWS:
        raise ValueError(f"limit debe estar entre 1 y {MAX_ROWS}.")
    params = {"format": "json", "qterm": text, "rows": limit, "os": 0, "fl": ",".join(FIELDS)}
    try:
        body = fetch(f"{ENDPOINT}?{urlencode(params)}", {}, timeout)
    except FetchError as exc:
        raise SourceError(_message(exc)) from None
    try:
        data = json.loads(body)
        documents = data["documents"]
        if not isinstance(documents, dict):
            raise TypeError
    except (ValueError, KeyError, TypeError):
        raise SourceError("El Banco Mundial devolvió una respuesta que no se entiende.") from None
    docs = [d for key, d in documents.items() if key.startswith("D") and isinstance(d, dict)]
    results = tuple(_result(d, i) for i, d in enumerate(docs, start=1))
    return SourcePage("worldbank", _int(data.get("total")), results)


def _message(exc: FetchError) -> str:
    if exc.kind == "timeout":
        return "El Banco Mundial no respondió a tiempo."
    if exc.kind == "network":
        return "No se pudo conectar con el Banco Mundial."
    return f"El Banco Mundial respondió con un error (HTTP {exc.status})."


def _int(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def _values(field: object, key: str) -> list[str]:
    """``{"0": {"author": "A"}, "1": {"author": "B"}}`` → ["A", "B"] (también acepta una lista)."""
    items = field.values() if isinstance(field, dict) else field if isinstance(field, list) else []
    out = []
    for item in items:
        value = item.get(key) if isinstance(item, dict) else item
        if text := clean_text(value):
            out.append(text)
    return out


def _result(doc: dict, rank: int) -> SourceResult:
    authors = _values(doc.get("authors"), "author")
    date = doc.get("docdt")
    match = _YEAR.match(date) if isinstance(date, str) else None
    raw_id = doc.get("id")
    return SourceResult(
        source="worldbank",
        source_id=str(raw_id) if raw_id is not None else "",
        rank=rank,
        title=clean_text(doc.get("display_title")),
        authors=tuple(authors[:10]),
        more_authors=max(0, len(authors) - 10),
        year=int(match.group(1)) if match else None,
        venue=VENUE,
        doc_type=clean_text(doc.get("docty")),
        language=clean_text(doc.get("lang")),
        doi=None,
        access=Access.FREE,
        url=web_url(doc.get("url")),
        free_url=web_url(doc.get("pdfurl")),
    )
