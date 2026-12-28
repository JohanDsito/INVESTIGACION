"""Cliente de ERIC (CLAUDE.md §18; verificado en la tarea 0, 27 dic. 2026).

- ``GET https://api.ies.ed.gov/eric/?search=…&format=json&rows=…&start=0&fields=…``, sin clave.
  ERIC se ofrece «free for public use»; su ``robots.txt`` no pone límites.
- **Por defecto une las palabras con O** (sus preguntas frecuentes): la consulta se arma con AND.
  No reduce las palabras a su raíz. Frases entre comillas rectas; ``NOT`` excluye (comprobado:
  «education AND quality AND Colombia» 149 = 92 sin «higher» + 57 con ella).
- Un paréntesis sin cerrar rompe la consulta (comprobado): se quitan los signos especiales de Solr
  y solo quedan palabras (con guion o apóstrofo dentro) y frases.
- **Acceso** (aprobado el 27 dic. 2026): ``e_fulltextauth = 1`` → «Gratis», con el PDF de
  ``files.eric.ed.gov/fulltext/<id>.pdf`` (abre, comprobado); si no, «Acceso no indicado por la fuente»:
  ERIC no tiene la copia, lo que no quiere decir que sea de pago. Se enlaza la ficha de ERIC y, si la
  hay, la página de la editorial (``url``; si es un DOI, va como DOI).
- Casi todo ERIC está en inglés: una búsqueda en español da muy pocos resultados.
"""

from __future__ import annotations

import json
import re
from urllib.parse import urlencode

from api.sources.http import Fetch, FetchError
from api.sources.http import fetch as default_fetch
from api.sources.model import Access, SourcePage, SourceResult, SourceError, clean_text, normalize_doi, web_url

ENDPOINT = "https://api.ies.ed.gov/eric/"
MAX_ROWS = 100
MAX_AUTHORS = 10
FIELDS = (
    "id", "title", "author", "publicationdateyear", "publicationtype", "source", "publisher",
    "language", "url", "e_fulltextauth",
)  # fmt: skip
RECORD_URL = "https://eric.ed.gov/?id={}"
PDF_URL = "https://files.eric.ed.gov/fulltext/{}.pdf"

_ID = re.compile(r"^E[DJ]\d+$")
_QUOTES = str.maketrans({"“": '"', "”": '"', "„": '"', "«": '"', "»": '"', "’": "'"})
_TOKEN = re.compile(r'(-?)"([^"]*)"?|(\S+)')
_WORD = re.compile(r"[^\W_]+(?:['-][^\W_]+)*")


def build_query(text: str) -> str:
    """Palabras y frases en Y; «-» o «NOT» delante excluyen. Cadena vacía si no queda nada que buscar."""
    include, exclude = [], []
    negate_next = False
    for match in _TOKEN.finditer(text.translate(_QUOTES)):
        minus, phrase, raw = match.groups()
        if phrase is not None:
            words = _WORD.findall(phrase)
            terms = [f'"{" ".join(words)}"'] if words else []
            negate = minus == "-"
        else:
            if raw in ("AND", "OR"):
                continue
            if raw == "NOT":
                negate_next = True
                continue
            negate = raw.startswith("-")
            terms = _WORD.findall(raw)
        if not terms:
            continue
        (exclude if negate or negate_next else include).extend(terms)
        negate_next = False
    if not include:
        return ""
    return " AND ".join(include + [f"NOT {t}" for t in exclude])


def search(query: str, *, fetch: Fetch = default_fetch, limit: int, timeout: float) -> SourcePage:
    text = " ".join(query.split())
    if not text:
        raise ValueError("La búsqueda está vacía.")
    if not 1 <= limit <= MAX_ROWS:
        raise ValueError(f"limit debe estar entre 1 y {MAX_ROWS}.")
    search_text = build_query(text)
    if not search_text:
        return SourcePage("eric", 0, ())
    params = {"search": search_text, "format": "json", "rows": limit, "start": 0, "fields": ",".join(FIELDS)}
    try:
        body = fetch(f"{ENDPOINT}?{urlencode(params)}", {}, timeout)
    except FetchError as exc:
        raise SourceError(_message(exc)) from None
    try:
        data = json.loads(body)["response"]
        docs = data["docs"]
        if not isinstance(docs, list):
            raise TypeError
        total = data.get("numFound")
    except (ValueError, KeyError, TypeError, AttributeError):
        raise SourceError("ERIC devolvió una respuesta que no se entiende.") from None
    docs = [d for d in docs if isinstance(d, dict)][:limit]
    total = total if isinstance(total, int) and not isinstance(total, bool) else None
    return SourcePage("eric", total, tuple(_result(d, i) for i, d in enumerate(docs, start=1)))


def _message(exc: FetchError) -> str:
    if exc.kind == "timeout":
        return "ERIC no respondió a tiempo."
    if exc.kind == "network":
        return "No se pudo conectar con ERIC."
    return f"ERIC respondió con un error (HTTP {exc.status})."


def _texts(value: object) -> list[str]:
    items = value if isinstance(value, list) else [value]
    return [t for item in items if (t := clean_text(item))]


def _year(value: object) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    if isinstance(value, str) and re.fullmatch(r"\d{4}", value.strip()):
        return int(value.strip())
    return None


def _result(doc: dict, rank: int) -> SourceResult:
    raw_id = doc.get("id") if isinstance(doc.get("id"), str) else ""
    valid_id = bool(_ID.match(raw_id))
    full_text = valid_id and type(doc.get("e_fulltextauth")) is int and doc.get("e_fulltextauth") == 1
    link = web_url(doc.get("url"))
    doi = normalize_doi(link)
    authors = _texts(doc.get("author"))
    types = sorted(set(_texts(doc.get("publicationtype"))))  # ERIC los da en orden variable
    languages = _texts(doc.get("language"))
    return SourceResult(
        source="eric",
        source_id=raw_id,
        rank=rank,
        title=clean_text(doc.get("title")),
        authors=tuple(authors[:MAX_AUTHORS]),
        more_authors=max(0, len(authors) - MAX_AUTHORS),
        year=_year(doc.get("publicationdateyear")),
        venue=clean_text(doc.get("source")) or clean_text(doc.get("publisher")),
        doc_type="; ".join(types) or None,
        language=languages[0] if languages else None,
        doi=doi,
        access=Access.FREE if full_text else Access.NOT_STATED,
        url=RECORD_URL.format(raw_id) if valid_id else None,
        free_url=PDF_URL.format(raw_id) if full_text else None,
        publisher_url=None if doi else link,
    )
