"""Consulta a varias fuentes a la vez (CLAUDE.md §17, tarea 3; §18, tarea 2).

Cada fuente corre en su propio hilo, con un tiempo máximo común (``timeout``). Si una falla o tarda
más, las demás salen igual y la que falló queda con su mensaje en español. Un hilo que se pasó del
tiempo sigue hasta que su propia espera de red lo corte; su respuesta se descarta.

Una fuente que rechaza al programa o pide una verificación de bots (:class:`SourceBlocked`) queda con
``blocked``: no se esquiva ni se reintenta, y se deja un aviso en el registro (sin la búsqueda) para el
desarrollador (§18).
"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass

from api.sources import eric, lareferencia, openalex, worldbank
from api.sources.http import Fetch
from api.sources.model import SOURCE_NAMES, SourceBlocked, SourceError, SourcePage

SOURCES = ("openalex", "worldbank", "eric", "lareferencia")
_TIMEOUT_MESSAGES = {
    "openalex": "OpenAlex no respondió a tiempo.",
    "worldbank": "El Banco Mundial no respondió a tiempo.",
    "eric": "ERIC no respondió a tiempo.",
    "lareferencia": "LA Referencia no respondió a tiempo.",
}
log = logging.getLogger("api.sources")
_POOL = ThreadPoolExecutor(max_workers=8, thread_name_prefix="fuentes")


@dataclass(frozen=True)
class SourceStatus:
    source: str
    ok: bool
    total: int | None
    returned: int
    message: str | None
    blocked: bool = False  # la fuente rechazó al programa o pidió verificar que no es un robot

    @property
    def name(self) -> str:
        return SOURCE_NAMES[self.source]


def _ask(
    source: str, query: str, fetch: Fetch, api_key: str | None, limit: int, timeout: float, worldbank_scope: str
) -> SourcePage:
    if source == "openalex":
        return openalex.search(query, fetch=fetch, api_key=api_key, limit=limit, timeout=timeout)
    if source == "eric":
        return eric.search(query, fetch=fetch, limit=limit, timeout=timeout)
    if source == "lareferencia":
        return lareferencia.search(query, fetch=fetch, limit=limit, timeout=timeout)
    return worldbank.search(query, fetch=fetch, limit=limit, timeout=timeout, scope=worldbank_scope)


def search_sources(
    query: str,
    *,
    sources: tuple[str, ...] = SOURCES,
    fetch: Fetch,
    openalex_key: str | None,
    limit: int,
    timeout: float,
    worldbank_scope: str = "all",
) -> tuple[list[SourcePage], list[SourceStatus]]:
    futures = {s: _POOL.submit(_ask, s, query, fetch, openalex_key, limit, timeout, worldbank_scope) for s in sources}
    wait(futures.values(), timeout=timeout)
    pages, statuses = [], []
    for source, future in futures.items():
        if not future.done():
            future.cancel()
            statuses.append(SourceStatus(source, False, None, 0, _TIMEOUT_MESSAGES[source]))
            continue
        try:
            page = future.result()
        except SourceBlocked as exc:
            log.warning("Fuente %s: consulta bloqueada por la fuente (no se esquiva)", SOURCE_NAMES[source])
            statuses.append(SourceStatus(source, False, None, 0, str(exc), blocked=True))
            continue
        except SourceError as exc:
            statuses.append(SourceStatus(source, False, None, 0, str(exc)))
            continue
        except Exception as exc:  # noqa: BLE001 — una fuente rota no tumba la búsqueda
            log.warning("Fuente %s: error inesperado %s", source, type(exc).__name__)  # sin la búsqueda
            statuses.append(SourceStatus(source, False, None, 0, f"{SOURCE_NAMES[source]} falló por un error inesperado."))
            continue
        pages.append(page)
        statuses.append(SourceStatus(source, True, page.total, len(page.results), None))
    return pages, statuses
