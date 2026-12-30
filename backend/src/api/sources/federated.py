"""Consulta a varias fuentes a la vez (CLAUDE.md §17, tarea 3; §18, tarea 2).

Cada fuente corre en su propio hilo, con un tiempo máximo común (``timeout``). Si una falla o tarda
más, las demás salen igual y la que falló queda con su mensaje en español. Un hilo que se pasó del
tiempo sigue hasta que su propia espera de red lo corte; su respuesta se descarta.

Una fuente que rechaza al programa o pide una verificación de bots (:class:`SourceBlocked`) queda con
``blocked``: no se esquiva ni se reintenta, y se deja un aviso en el registro (sin la búsqueda) para el
desarrollador (§18).

Español e inglés a la vez (§19, tarea 3): :func:`search_languages` lanza las dos versiones de la búsqueda
juntas, con el mismo tiempo máximo común; cada fuente e idioma tiene su propio estado.

Búsqueda web (§21, tarea 1): cada grupo de sitios (``web_gov``, ``web_org``, ``web_press``) es una fuente más,
consultada con :class:`api.sources.web.WebClients`. ``sources_by_language`` dice qué fuentes reciben cada
versión (la web, por defecto, solo la española). Sin cupo en el mes, su estado lleva ``quota``.
"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass

from api.sources import eric, lareferencia, openalex, worldbank
from api.sources.http import Fetch
from api.sources.model import SOURCE_NAMES, SourceBlocked, SourceError, SourcePage, SourceQuotaExhausted
from api.sources.web import GROUP_KEYS, WebClients

SOURCES = ("openalex", "worldbank", "eric", "lareferencia", *GROUP_KEYS)
_TIMEOUT_MESSAGES = {
    "openalex": "OpenAlex no respondió a tiempo.",
    "worldbank": "El Banco Mundial no respondió a tiempo.",
    "eric": "ERIC no respondió a tiempo.",
    "lareferencia": "LA Referencia no respondió a tiempo.",
    **{g: "El buscador web no respondió a tiempo." for g in GROUP_KEYS},
}
log = logging.getLogger("api.sources")
_POOL = ThreadPoolExecutor(max_workers=24, thread_name_prefix="fuentes")  # 7 fuentes × 2 idiomas, y margen


@dataclass(frozen=True)
class SourceStatus:
    source: str
    ok: bool
    total: int | None
    returned: int
    message: str | None
    blocked: bool = False  # la fuente rechazó al programa o pidió verificar que no es un robot
    quota: bool = False  # búsqueda web: se acabó el cupo del mes
    provider: str | None = None  # búsqueda web: buscador que respondió («tavily» o «brave»)

    @property
    def name(self) -> str:
        return SOURCE_NAMES[self.source]


def _ask(
    source: str, query: str, fetch: Fetch, api_key: str | None, limit: int, timeout: float, worldbank_scope: str,
    web: WebClients | None,
) -> SourcePage:
    if source in GROUP_KEYS:
        if web is None:
            raise SourceError("La búsqueda web no está configurada en este servidor.")
        return web.search(source, query, limit=min(limit, 20), timeout=timeout)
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
    web: WebClients | None = None,
) -> tuple[list[SourcePage], list[SourceStatus]]:
    return search_languages(
        {"es": query}, sources=sources, fetch=fetch, openalex_key=openalex_key, limit=limit, timeout=timeout,
        worldbank_scope=worldbank_scope, web=web,
    )["es"]  # fmt: skip


def search_languages(
    queries: dict[str, str],
    *,
    sources: tuple[str, ...] = SOURCES,
    fetch: Fetch,
    openalex_key: str | None,
    limit: int,
    timeout: float,
    worldbank_scope: str = "all",
    web: WebClients | None = None,
    sources_by_language: dict[str, tuple[str, ...]] | None = None,
) -> dict[str, tuple[list[SourcePage], list[SourceStatus]]]:
    """Cada versión de la búsqueda (``{"es": …, "en": …}``) en cada fuente, todas a la vez.

    ``sources_by_language``: las fuentes de cada versión (sin él, todas las de ``sources``)."""
    futures = {
        (lang, s): _POOL.submit(_ask, s, query, fetch, openalex_key, limit, timeout, worldbank_scope, web)
        for lang, query in queries.items()
        for s in (sources_by_language or {}).get(lang, sources)
        if s in sources
    }
    wait(futures.values(), timeout=timeout)
    out: dict[str, tuple[list[SourcePage], list[SourceStatus]]] = {lang: ([], []) for lang in queries}
    for (lang, source), future in futures.items():
        pages, statuses = out[lang]
        if not future.done():
            future.cancel()
            if source in GROUP_KEYS and web is not None:
                web.meter.add("tavily" if web.tavily_key else "brave", 1)  # pudo cobrarse: se cuenta
            statuses.append(SourceStatus(source, False, None, 0, _TIMEOUT_MESSAGES[source]))
            continue
        try:
            page = future.result()
        except SourceQuotaExhausted as exc:
            statuses.append(SourceStatus(source, False, None, 0, str(exc), quota=True))
            continue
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
        statuses.append(SourceStatus(source, True, page.total, len(page.results), None, provider=page.provider))
    return out
