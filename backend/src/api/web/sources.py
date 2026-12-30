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
- **Español e inglés a la vez** (§19, tarea 3): con ``english`` (activo por defecto) cada fuente recibe
  también la versión en inglés, con el mismo tiempo máximo y ``limit`` resultados por fuente y por idioma.
  La versión sale del glosario (``api.sources.translate``) o, si el investigador la corrigió, de ``q_en``,
  tal como la escribió. Bloque ``english``: la versión usada, su origen, si se buscó, las traducciones
  propuestas (por revisar), las palabras que se quitaron (para «Agregar al glosario») y los avisos. Cada
  fuente da el estado y el total de cada idioma (``languages``) y cada resultado, con qué versión se
  encontró (``found_with``); el mismo registro en los dos idiomas sale una vez (``api.sources.bilingual``).
  No se busca en inglés si la versión queda vacía, es igual a la española o solo repite nombres propios que
  no cambian: el aviso dice por qué.
- **Búsqueda web** (§21, tarea 1): tres fuentes más, ``web_gov``, ``web_org`` y ``web_press``, una consulta
  a Tavily por grupo de sitios (``api.sources.web``). Solo en español salvo con ``web_english``. Cada resultado
  trae título, enlace, fragmento corto (``snippet``), fecha (``published``) y plataforma (``venue``); nunca el
  texto completo. Los resultados no se guardan: solo los créditos del mes (``admin.web_search_usage``), y el
  bloque ``web`` dice cuántas búsquedas quedan. Sin cupo (y sin Brave), los grupos quedan con «quota» y un
  solo aviso; las demás fuentes siguen. Sin ``TAVILY_API_KEY`` ni ``BRAVE_API_KEY``, quedan «disabled».
  **Solo se busca en la web si sus grupos se nombran en ``source``** (gasta créditos); sin ``source``, las
  cuatro fuentes académicas, como antes.
  ``GET /sources/web``: grupos con sus sitios, uso del mes y aviso de privacidad.
"""

from __future__ import annotations

from typing import Annotated, Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Request

from api.glossary import active_entries, norm_term
from api.sources import tavily, web_usage
from api.sources.bilingual import merge_languages
from api.sources.federated import SOURCES, SourceStatus, search_languages
from api.sources.http import fetch as default_fetch
from api.sources.http import post_json as default_post
from api.sources.manual import manual_links
from api.sources.duplicates import Listed, duplicate_label, label_duplicates, normalize_title
from api.sources.model import ACCESS_LABELS, SOURCE_NAMES
from api.sources.translate import translate
from api.sources.web import GROUP_KEYS, GROUPS, MONTH_EXHAUSTED, NOT_CONFIGURED, WebClients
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
WEB_PRIVACY = (
    "Las búsquedas web se envían a Tavily (o, si se acaba su cupo, a Brave), que puede guardarlas y usarlas "
    "para entrenar sus modelos. Los resultados se muestran y no se guardan."
)
WEB_ATTRIBUTION = {"tavily": " Búsqueda web: Tavily (tavily.com).", "brave": " Búsqueda web: Brave Search."}
USAGE_TIMEOUT_S = 5
SourceKey = Literal["openalex", "worldbank", "eric", "lareferencia", "web_gov", "web_org", "web_press"]
LANGUAGES = ("es", "en")
NOT_SEARCHED = {
    "off": "La búsqueda en inglés está desactivada.",
    "same": "La versión en inglés es igual a la española: se buscó una sola vez.",
    "only_names": (
        "No se hizo la búsqueda en inglés: solo quedaban nombres propios o siglas que no cambian ({}). "
        "Agrega al glosario las demás palabras o escribe la versión en inglés."
    ),
}


def _library_titles(conn: psycopg.Connection) -> dict[str, list[str]]:
    by_title: dict[str, list[str]] = {}
    for doc_id, title in conn.execute(
        "SELECT doc_id, title FROM documents WHERE title IS NOT NULL ORDER BY length(doc_id), doc_id"
    ):
        if key := normalize_title(title):
            by_title.setdefault(key, []).append(doc_id)
    return by_title


def _status_word(s: SourceStatus) -> str:
    return "ok" if s.ok else "blocked" if s.blocked else "quota" if s.quota else "error"


def _status(by_language: dict[str, SourceStatus], queries: dict[str, str], returned: int) -> dict:
    """Estado de una fuente: «ok» si respondió con alguna versión; total y mensaje, los del español (o de la
    única versión buscada); el detalle de cada idioma en ``languages``."""
    first = next(by_language[lang] for lang in LANGUAGES if lang in by_language)
    any_ok = any(s.ok for s in by_language.values())
    all_blocked = all(s.blocked for s in by_language.values())
    all_quota = all(s.quota for s in by_language.values())
    status = "ok" if any_ok else "blocked" if all_blocked else "quota" if all_quota else "error"
    provider = next((s.provider for s in by_language.values() if s.provider), None)
    return {
        "source": first.source, "name": first.name, "status": status, "total": first.total,
        "returned": returned, "message": first.message, "provider": provider,
        "languages": [
            {"language": lang, "query": queries[lang], "status": _status_word(s), "total": s.total,
             "returned": s.returned, "message": s.message}
            for lang in LANGUAGES if (s := by_language.get(lang)) is not None
        ],
    }  # fmt: skip


def _english(text: str, english: bool, q_en: str | None, conn: psycopg.Connection) -> dict:
    """La versión en inglés: corregida por el investigador (``q_en``) o del glosario."""
    edited = " ".join((q_en or "").split())
    block = {"query": "", "origin": "edited" if edited else "glossary", "searched": False, "proposed": [],
             "dropped": [], "kept": [], "notices": []}  # fmt: skip
    if not english:
        block["notices"] = [NOT_SEARCHED["off"]]
        return block
    if edited:
        block["query"] = edited
        if norm_term(edited) == norm_term(text):
            block["notices"] = [NOT_SEARCHED["same"]]
        else:
            block["searched"] = True
        return block
    t = translate(text, active_entries(conn))
    block.update(
        query=t.query, dropped=list(t.dropped), kept=list(t.kept), notices=list(t.notices),
        proposed=[{"written": u.written, "term_es": u.term_es, "term_en": u.term_en} for u in t.proposed],
    )  # fmt: skip
    if t.is_empty:
        return block  # el aviso ya lo da la traducción
    if t.same_as_source:
        block["notices"].append(NOT_SEARCHED["same"])
    elif not t.translates_something:
        names = ", ".join(f"«{u.term_es}»" for u in t.used if not u.excluded) or ", ".join(f"«{k}»" for k in t.kept)
        block["notices"].append(NOT_SEARCHED["only_names"].format(names))
    else:
        block["searched"] = True
    return block


def _result(item: Listed, library: dict[str, list[str]], found: dict[tuple[str, str], tuple[str, ...]]) -> dict:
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
        "found_with": list(found.get((r.source, r.source_id), ("es",))),
        "snippet": r.snippet,
        "published": r.published,
    }


def _web_clients(request: Request) -> WebClients | None:
    settings = request.app.state.settings
    if not (settings.tavily_api_key or settings.brave_api_key):
        return None
    return WebClients(
        tavily_key=settings.tavily_api_key, brave_key=settings.brave_api_key,
        post=getattr(request.app.state, "web_post", None) or default_post,
        fetch=getattr(request.app.state, "source_fetch", None) or default_fetch,
        meter=tavily.CreditMeter(),
    )  # fmt: skip


def _usage(request: Request, conn: psycopg.Connection) -> dict | None:
    """Cuántas búsquedas web quedan en el mes (``api.sources.web_usage``); ``None`` sin clave de Tavily."""
    settings = request.app.state.settings
    if not settings.tavily_api_key:
        return None
    fetch = getattr(request.app.state, "source_fetch", None) or default_fetch
    month = web_usage.current_month(conn)
    own = web_usage.month_credits(conn, "tavily")
    official = request.app.state.web_usage_cache.get(
        lambda: tavily.account_usage(fetch=fetch, api_key=settings.tavily_api_key, timeout=USAGE_TIMEOUT_S),
        own=own, month=month,
    )  # fmt: skip
    return web_usage.compute(own=own, official=official, default_limit=settings.tavily_monthly_credits,
                             per_search=len(GROUP_KEYS), month=month)  # fmt: skip


@router.get("/sources/web")
def web_info(request: Request, conn: Annotated[psycopg.Connection, Depends(get_conn)]) -> dict:
    """Los grupos de sitios de la búsqueda web (prioridad del cliente primero), el uso del mes y la privacidad."""
    settings = request.app.state.settings
    return {
        "configured": bool(settings.tavily_api_key or settings.brave_api_key),
        "brave": bool(settings.brave_api_key),
        "groups": [
            {"key": key, "label": g.label,
             "sites": [{"domain": s.domain, "name": s.name, "priority": s.priority} for s in g.sites]}
            for key, g in GROUPS.items()
        ],
        "usage": _usage(request, conn),
        "privacy": WEB_PRIVACY,
    }  # fmt: skip


@router.get("/sources/search")
def search_sources_route(
    request: Request,
    q: Annotated[str, Query(min_length=1, max_length=MAX_QUERY)],
    conn: Annotated[psycopg.Connection, Depends(get_conn)],
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
    source: Annotated[list[SourceKey] | None, Query()] = None,
    wb_scope: Literal["all", "studies", "studies_evaluations"] = "all",
    english: bool = True,
    q_en: Annotated[str | None, Query(max_length=MAX_QUERY)] = None,
    web_english: bool = False,
) -> dict:
    """Busca ``q`` en las fuentes (todas, o las de ``source``); ``limit`` resultados por fuente y por idioma.

    ``wb_scope``: qué tipos de documento se piden al Banco Mundial (no cambia OpenAlex). ``english``: buscar
    también en inglés; ``q_en``: la versión en inglés corregida por el investigador (sin ella, el glosario)."""
    text = " ".join(q.split())
    if not text:
        raise HTTPException(400, "Escribe qué quieres buscar.")
    settings = request.app.state.settings
    web = _web_clients(request)
    # La búsqueda web gasta créditos: solo si sus grupos se nombran en ``source``; sin ``source``, las académicas
    chosen = tuple(s for s in SOURCES if (s in source if source else s not in GROUP_KEYS))
    unconfigured = [s for s in chosen if s in GROUP_KEYS and web is None]
    disabled = [s for s in chosen if s in settings.sources_disabled and s not in unconfigured]
    asked = tuple(s for s in chosen if s not in disabled and s not in unconfigured)
    fetch = getattr(request.app.state, "source_fetch", None) or default_fetch
    english_block = _english(text, english, q_en, conn)
    queries = {"es": text}
    if english_block["searched"]:
        queries["en"] = english_block["query"]
    by_language = {"es": asked, "en": tuple(s for s in asked if s not in GROUP_KEYS or web_english)}
    answers = {}
    if asked:
        answers = search_languages(
            queries, sources=asked, fetch=fetch, openalex_key=settings.openalex_api_key,
            limit=limit, timeout=settings.sources_timeout, worldbank_scope=wb_scope,
            web=web, sources_by_language=by_language,
        )  # fmt: skip
    if web is not None:
        web_usage.record(conn, web.meter.close())  # solo el número de créditos, nunca la consulta
    pages, found = merge_languages({lang: a[0] for lang, a in answers.items()}, sources=asked)
    returned = {p.source: len(p.results) for p in pages}
    by_source = {}
    for s in asked:
        by_language = {lang: st for lang, (_, statuses) in answers.items() for st in statuses if st.source == s}
        by_source[s] = _status(by_language, queries, returned.get(s, 0))
    for s in disabled:
        by_source[s] = {"source": s, "name": SOURCE_NAMES[s], "status": "disabled", "total": None, "returned": 0,
                        "message": DISABLED_MESSAGE.format(SOURCE_NAMES[s]), "languages": [], "provider": None}  # fmt: skip
    for s in unconfigured:
        by_source[s] = {"source": s, "name": SOURCE_NAMES[s], "status": "disabled", "total": None, "returned": 0,
                        "message": NOT_CONFIGURED, "languages": [], "provider": None}  # fmt: skip
    web_statuses = [by_source[s] for s in asked if s in GROUP_KEYS]
    quota = bool(web_statuses) and any(st["status"] == "quota" for st in web_statuses)
    providers = {st["provider"] for st in web_statuses if st["provider"]}
    provider = "brave" if "brave" in providers else "tavily" if providers else None
    library = _library_titles(conn)
    notes = []
    if "openalex" in asked and not settings.openalex_api_key:
        notes.append(NO_KEY_NOTE)
    listed = label_duplicates(pages)
    unavailable = {
        s for s, st in by_source.items()
        if st["status"] in ("blocked", "disabled") or any(lang["status"] == "blocked" for lang in st["languages"])
    }  # una fuente que bloquea con cualquiera de las dos versiones tiene su enlace manual
    return {
        "query": text,
        "sources": [by_source[s] for s in chosen],
        "manual_links": manual_links(text, unavailable),
        "results": [_result(item, library, found) for item in listed],
        "english": english_block,
        "worldbank_scope": wb_scope,
        "possible_duplicates": sum(item.duplicate is not None for item in listed),
        "notes": notes,
        "attribution": ATTRIBUTION + (WEB_ATTRIBUTION[provider] if provider else ""),
        "web": {
            "configured": web is not None,
            "asked": bool(web_statuses),
            "english": web_english,
            "provider": provider,
            "quota_exhausted": quota,
            "notice": MONTH_EXHAUSTED if quota else None,
            "usage": _usage(request, conn) if web is not None else None,
            "privacy": WEB_PRIVACY,
        },
    }
