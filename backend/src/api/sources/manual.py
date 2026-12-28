"""Enlaces para buscar a mano, en el navegador del investigador (CLAUDE.md §18).

- **CEPAL**, siempre: su ``robots.txt`` prohíbe a los programas su API (``/server/``, ``/api/``), así que
  el sistema no la consulta. OpenAlex cubre sus series (p. ej., la Revista de la CEPAL); este enlace abre
  la misma búsqueda en su repositorio (DSpace 7: ``/search?query=…``). El sistema nunca abre este enlace.
- **LA Referencia**, solo si está bloqueada o desactivada: la misma búsqueda en su sitio.
"""

from __future__ import annotations

from urllib.parse import urlencode

from api.sources import lareferencia

CEPAL_SEARCH = "https://repositorio.cepal.org/search"


def cepal_search_url(query: str) -> str:
    return f"{CEPAL_SEARCH}?{urlencode({'query': ' '.join(query.split())})}"


def manual_links(query: str, unavailable: set[str]) -> list[dict]:
    """``unavailable``: fuentes elegidas que no respondieron por bloqueo o porque están desactivadas."""
    links = [{"key": "cepal", "label": "Buscar en el repositorio de la CEPAL", "url": cepal_search_url(query)}]
    if "lareferencia" in unavailable:
        links.append({"key": "lareferencia", "label": "Buscar en LA Referencia", "url": lareferencia.manual_search_url(query)})
    return links
