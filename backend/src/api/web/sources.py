"""Ruta ``GET /sources/search``: buscar fuentes en internet (CLAUDE.md §17, tarea 3).

- Solo sesión web (el token del procesador recibe 403).
- OpenAlex y el Banco Mundial a la vez, con ``settings.sources_timeout`` segundos como máximo cada uno;
  si una fuente falla, las demás salen igual y la que falló dice por qué.
- La búsqueda viaja en la consulta (``?q=…``): el registro de acceso no la guarda (``api.web.app``) y
  esta ruta no la registra. La clave de OpenAlex va en una cabecera, nunca en la dirección ni en los registros.
- «Ya está en tu biblioteca»: mismo título normalizado que un documento cargado (sin mayúsculas, tildes ni
  signos). Es una pista: dos ediciones distintas pueden tener el mismo título.
"""

from __future__ import annotations

from typing import Annotated, Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Request

from api.sources.federated import SOURCES, search_sources
from api.sources.http import fetch as default_fetch
from api.sources.merge import MergedResult, merge, normalize_title
from api.sources.model import ACCESS_LABELS, SOURCE_NAMES

from .auth import require_web
from .database import get_conn

router = APIRouter(dependencies=[Depends(require_web)])

MAX_QUERY = 300
DEFAULT_LIMIT = 20
MAX_LIMIT = 50
NO_KEY_NOTE = (
    "OpenAlex se consulta sin clave: comparte un límite diario con otros usuarios de este servidor "
    "y puede dejar de responder antes de lo normal."
)
ATTRIBUTION = "Datos de OpenAlex (openalex.org), CC0, y del Banco Mundial (Documents & Reports)."


def _library_titles(conn: psycopg.Connection) -> dict[str, list[str]]:
    by_title: dict[str, list[str]] = {}
    for doc_id, title in conn.execute(
        "SELECT doc_id, title FROM documents WHERE title IS NOT NULL ORDER BY length(doc_id), doc_id"
    ):
        if key := normalize_title(title):
            by_title.setdefault(key, []).append(doc_id)
    return by_title


def _result(m: MergedResult, library: dict[str, list[str]]) -> dict:
    return {
        "title": m.title,
        "authors": list(m.authors),
        "more_authors": m.more_authors,
        "year": m.year,
        "venue": m.venue,
        "doc_type": m.doc_type,
        "language": m.language,
        "doi": m.doi,
        "doi_url": m.doi_url,
        "access": m.access.value,
        "access_label": ACCESS_LABELS[m.access],
        "url": m.url,
        "free_url": m.free_url,
        "found_in": [
            {"source": f.source, "name": SOURCE_NAMES[f.source], "source_id": f.source_id, "url": f.url}
            for f in m.found_in
        ],
        "in_library": library.get(normalize_title(m.title), []) if m.title else [],
    }


@router.get("/sources/search")
def search_sources_route(
    request: Request,
    q: Annotated[str, Query(min_length=1, max_length=MAX_QUERY)],
    conn: Annotated[psycopg.Connection, Depends(get_conn)],
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
    source: Annotated[list[Literal["openalex", "worldbank"]] | None, Query()] = None,
) -> dict:
    """Busca ``q`` en las fuentes (todas, o las de ``source``); ``limit`` resultados por fuente."""
    text = " ".join(q.split())
    if not text:
        raise HTTPException(400, "Escribe qué quieres buscar.")
    settings = request.app.state.settings
    chosen = tuple(s for s in SOURCES if not source or s in source)
    fetch = getattr(request.app.state, "source_fetch", None) or default_fetch
    pages, statuses = search_sources(
        text, sources=chosen, fetch=fetch, openalex_key=settings.openalex_api_key,
        limit=limit, timeout=settings.sources_timeout,
    )  # fmt: skip
    library = _library_titles(conn)
    notes = []
    if "openalex" in chosen and not settings.openalex_api_key:
        notes.append(NO_KEY_NOTE)
    return {
        "query": text,
        "sources": [
            {"source": s.source, "name": s.name, "status": "ok" if s.ok else "error", "total": s.total,
             "returned": s.returned, "message": s.message}
            for s in statuses
        ],  # fmt: skip
        "results": [_result(m, library) for m in merge(pages)],
        "notes": notes,
        "attribution": ATTRIBUTION,
    }
