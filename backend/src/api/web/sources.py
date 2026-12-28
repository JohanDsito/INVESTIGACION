"""Ruta ``GET /sources/search``: buscar fuentes en internet (CLAUDE.md §17, tarea 3; §18, tarea 2).

- Solo sesión web (el token del procesador recibe 403).
- OpenAlex, el Banco Mundial, ERIC y LA Referencia a la vez, con ``settings.sources_timeout`` segundos como
  máximo cada una; si una fuente falla, las demás salen igual y la que falló dice por qué. Estado de cada
  fuente: «ok», «error», «blocked» (rechazó al programa o pidió verificar que no es un robot: no se
  esquiva) o «disabled» (apagada con ``SOURCES_DISABLED``: no se consulta).
- ``manual_links``: buscar a mano en el navegador. El repositorio de la CEPAL siempre (su ``robots.txt``
  prohíbe a los programas su API) y LA Referencia si está bloqueada o desactivada (``api.sources.manual``).
- La búsqueda viaja en la consulta (``?q=…``): el registro de acceso no la guarda (``api.web.app``) y
  esta ruta no la registra. La clave de OpenAlex va en una cabecera, nunca en la dirección ni en los registros.
- **Nada se une ni se esconde** (decisión del 27 dic. 2026): cada registro de cada fuente es un resultado
  numerado; los posibles duplicados llevan ``duplicate`` (número del parecido, motivo y etiqueta en
  español) y salen justo debajo de él (``api.sources.duplicates``). El investigador decide.
- Banco Mundial: cada resultado lleva su grupo de tipo de documento (``doc_group``: estudio o informe,
  evaluación o diseño de proyecto, administrativo de proyecto u otro) y ``wb_scope`` elige qué traer
  («all» por defecto: todo se muestra; «studies»; «studies_evaluations»). Propuesta aprobada el 27 dic. 2026.
- ``other_copies``: las otras copias abiertas que conoce la fuente (hoy, OpenAlex), por si el enlace
  principal ya no abre (propuesta aprobada el 27 dic. 2026).
- «Ya está en tu biblioteca»: mismo título normalizado que un documento cargado (sin mayúsculas, tildes ni
  signos). Es una pista: dos ediciones distintas pueden tener el mismo título.
"""

from __future__ import annotations

from typing import Annotated, Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Request

from api.sources.federated import SOURCES, SourceStatus, search_sources
from api.sources.http import fetch as default_fetch
from api.sources.manual import manual_links
from api.sources.duplicates import Listed, duplicate_label, label_duplicates, normalize_title
from api.sources.model import ACCESS_LABELS, SOURCE_NAMES
from api.sources.worldbank import GROUP_LABELS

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
ATTRIBUTION = (
    "Datos de OpenAlex (openalex.org), CC0; del Banco Mundial (Documents & Reports); de ERIC (eric.ed.gov), "
    "del Instituto de Ciencias de la Educación de los EE. UU.; y de LA Referencia (lareferencia.info)."
)
DISABLED_MESSAGE = "{} está desactivada en este servidor: no se consultó. Puedes buscar a mano con su enlace."


def _library_titles(conn: psycopg.Connection) -> dict[str, list[str]]:
    by_title: dict[str, list[str]] = {}
    for doc_id, title in conn.execute(
        "SELECT doc_id, title FROM documents WHERE title IS NOT NULL ORDER BY length(doc_id), doc_id"
    ):
        if key := normalize_title(title):
            by_title.setdefault(key, []).append(doc_id)
    return by_title


def _status(s: SourceStatus) -> dict:
    status = "ok" if s.ok else "blocked" if s.blocked else "error"
    return {"source": s.source, "name": s.name, "status": status, "total": s.total, "returned": s.returned,
            "message": s.message}  # fmt: skip


def _result(item: Listed, library: dict[str, list[str]]) -> dict:
    r, d = item.result, item.duplicate
    return {
        "number": item.number,
        "source": r.source,
        "source_name": SOURCE_NAMES[r.source],
        "source_id": r.source_id,
        "title": r.title,
        "authors": list(r.authors),
        "more_authors": r.more_authors,
        "year": r.year,
        "venue": r.venue,
        "doc_type": r.doc_type,
        "language": r.language,
        "doi": r.doi,
        "doi_url": r.doi_url,
        "access": r.access.value,
        "access_label": ACCESS_LABELS[r.access],
        "url": r.url,
        "free_url": r.free_url,
        "publisher_url": r.publisher_url,
        "other_copies": [{"url": c.url, "host": c.host, "name": c.name, "version": c.version} for c in r.other_copies],
        "doc_group": r.doc_group,
        "doc_group_label": GROUP_LABELS[r.doc_group] if r.doc_group else None,
        "in_library": library.get(normalize_title(r.title), []) if r.title else [],
        "duplicate": {"of": d.of, "reason": d.reason, "label": duplicate_label(d)} if d else None,
    }


@router.get("/sources/search")
def search_sources_route(
    request: Request,
    q: Annotated[str, Query(min_length=1, max_length=MAX_QUERY)],
    conn: Annotated[psycopg.Connection, Depends(get_conn)],
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
    source: Annotated[list[Literal["openalex", "worldbank", "eric", "lareferencia"]] | None, Query()] = None,
    wb_scope: Literal["all", "studies", "studies_evaluations"] = "all",
) -> dict:
    """Busca ``q`` en las fuentes (todas, o las de ``source``); ``limit`` resultados por fuente.

    ``wb_scope``: qué tipos de documento se piden al Banco Mundial (no cambia OpenAlex)."""
    text = " ".join(q.split())
    if not text:
        raise HTTPException(400, "Escribe qué quieres buscar.")
    settings = request.app.state.settings
    chosen = tuple(s for s in SOURCES if not source or s in source)
    disabled = [s for s in chosen if s in settings.sources_disabled]
    asked = tuple(s for s in chosen if s not in disabled)
    fetch = getattr(request.app.state, "source_fetch", None) or default_fetch
    pages, statuses = [], []
    if asked:
        pages, statuses = search_sources(
            text, sources=asked, fetch=fetch, openalex_key=settings.openalex_api_key,
            limit=limit, timeout=settings.sources_timeout, worldbank_scope=wb_scope,
        )  # fmt: skip
    by_source = {s.source: _status(s) for s in statuses}
    for s in disabled:
        by_source[s] = {"source": s, "name": SOURCE_NAMES[s], "status": "disabled", "total": None, "returned": 0,
                        "message": DISABLED_MESSAGE.format(SOURCE_NAMES[s])}  # fmt: skip
    library = _library_titles(conn)
    notes = []
    if "openalex" in asked and not settings.openalex_api_key:
        notes.append(NO_KEY_NOTE)
    listed = label_duplicates(pages)
    unavailable = {s for s, st in by_source.items() if st["status"] in ("blocked", "disabled")}
    return {
        "query": text,
        "sources": [by_source[s] for s in chosen],
        "manual_links": manual_links(text, unavailable),
        "results": [_result(item, library) for item in listed],
        "worldbank_scope": wb_scope,
        "possible_duplicates": sum(item.duplicate is not None for item in listed),
        "notes": notes,
        "attribution": ATTRIBUTION,
    }
