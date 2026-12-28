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
"""

from __future__ import annotations

from typing import Annotated, Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Request

from api.glossary import active_entries, norm_term
from api.sources.bilingual import merge_languages
from api.sources.federated import SOURCES, SourceStatus, search_languages
from api.sources.http import fetch as default_fetch
from api.sources.manual import manual_links
from api.sources.duplicates import Listed, duplicate_label, label_duplicates, normalize_title
from api.sources.model import ACCESS_LABELS, SOURCE_NAMES
from api.sources.translate import translate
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
    return "ok" if s.ok else "blocked" if s.blocked else "error"


def _status(by_language: dict[str, SourceStatus], queries: dict[str, str], returned: int) -> dict:
    """Estado de una fuente: «ok» si respondió con alguna versión; total y mensaje, los del español (o de la
    única versión buscada); el detalle de cada idioma en ``languages``."""
    first = next(by_language[lang] for lang in LANGUAGES if lang in by_language)
    any_ok = any(s.ok for s in by_language.values())
    all_blocked = all(s.blocked for s in by_language.values())
    status = "ok" if any_ok else "blocked" if all_blocked else "error"
    return {
        "source": first.source, "name": first.name, "status": status, "total": first.total,
        "returned": returned, "message": first.message,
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
    }


@router.get("/sources/search")
def search_sources_route(
    request: Request,
    q: Annotated[str, Query(min_length=1, max_length=MAX_QUERY)],
    conn: Annotated[psycopg.Connection, Depends(get_conn)],
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
    source: Annotated[list[Literal["openalex", "worldbank", "eric", "lareferencia"]] | None, Query()] = None,
    wb_scope: Literal["all", "studies", "studies_evaluations"] = "all",
    english: bool = True,
    q_en: Annotated[str | None, Query(max_length=MAX_QUERY)] = None,
) -> dict:
    """Busca ``q`` en las fuentes (todas, o las de ``source``); ``limit`` resultados por fuente y por idioma.

    ``wb_scope``: qué tipos de documento se piden al Banco Mundial (no cambia OpenAlex). ``english``: buscar
    también en inglés; ``q_en``: la versión en inglés corregida por el investigador (sin ella, el glosario)."""
    text = " ".join(q.split())
    if not text:
        raise HTTPException(400, "Escribe qué quieres buscar.")
    settings = request.app.state.settings
    chosen = tuple(s for s in SOURCES if not source or s in source)
    disabled = [s for s in chosen if s in settings.sources_disabled]
    asked = tuple(s for s in chosen if s not in disabled)
    fetch = getattr(request.app.state, "source_fetch", None) or default_fetch
    english_block = _english(text, english, q_en, conn)
    queries = {"es": text}
    if english_block["searched"]:
        queries["en"] = english_block["query"]
    answers = {}
    if asked:
        answers = search_languages(
            queries, sources=asked, fetch=fetch, openalex_key=settings.openalex_api_key,
            limit=limit, timeout=settings.sources_timeout, worldbank_scope=wb_scope,
        )  # fmt: skip
    pages, found = merge_languages({lang: a[0] for lang, a in answers.items()}, sources=asked)
    returned = {p.source: len(p.results) for p in pages}
    by_source = {}
    for s in asked:
        by_language = {lang: st for lang, (_, statuses) in answers.items() for st in statuses if st.source == s}
        by_source[s] = _status(by_language, queries, returned.get(s, 0))
    for s in disabled:
        by_source[s] = {"source": s, "name": SOURCE_NAMES[s], "status": "disabled", "total": None, "returned": 0,
                        "message": DISABLED_MESSAGE.format(SOURCE_NAMES[s]), "languages": []}  # fmt: skip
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
        "attribution": ATTRIBUTION,
    }
