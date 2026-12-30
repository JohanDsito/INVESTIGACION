"""Formato común de los resultados de fuentes externas (CLAUDE.md §17).

Etiquetas de acceso (decisión del 27 dic. 2026; R2: no afirmar más de lo que dice la fuente):
«Gratis», «Versión gratuita legal», «Sin copia gratuita conocida» y «De pago», esta última solo
si la fuente lo dice expresamente (ninguna de las fuentes actuales lo dice). Si la fuente no dice
nada del acceso, «Acceso no indicado por la fuente», nunca «Gratis» (decisión del 27 dic. 2026, §18).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from urllib.parse import urlsplit


class Access(str, Enum):
    FREE = "free"  # gratis en la editorial o en el organismo
    LEGAL_FREE_COPY = "legal_free_copy"  # copia gratuita legal fuera de la editorial (repositorio)
    NO_KNOWN_FREE_COPY = "no_known_free_copy"  # la fuente no conoce una copia gratuita
    PAID = "paid"  # solo si la fuente lo dice expresamente
    NOT_STATED = "not_stated"  # la fuente no dice nada del acceso


ACCESS_LABELS = {
    Access.FREE: "Gratis",
    Access.LEGAL_FREE_COPY: "Versión gratuita legal",
    Access.NO_KNOWN_FREE_COPY: "Sin copia gratuita conocida",
    Access.PAID: "De pago",
    Access.NOT_STATED: "Acceso no indicado por la fuente",
}

SOURCE_NAMES = {
    "openalex": "OpenAlex",
    "worldbank": "Banco Mundial",
    "eric": "ERIC",
    "lareferencia": "LA Referencia",
    # Búsqueda web en sitios elegidos (§21): una consulta por grupo de sitios (api.sources.web).
    "web_gov": "Web · Gobierno de Colombia",
    "web_org": "Web · Organismos y fundaciones",
    "web_press": "Web · Prensa y revistas",
}


class SourceError(Exception):
    """Una fuente no respondió o respondió mal; el mensaje, en español, se muestra al investigador."""


class SourceBlocked(SourceError):
    """La fuente rechazó al programa o pidió una verificación de bots. No se intenta esquivar (§18)."""


class SourceQuotaExhausted(SourceError):
    """Se acabó el cupo del mes del buscador web (Tavily 432/433, Brave 429 «QUOTA_LIMITED» o 402)."""


@dataclass(frozen=True)
class Copy:
    """Otra copia abierta del mismo trabajo (otro sitio), para cuando el enlace principal no abre."""

    url: str
    host: str  # nombre del sitio («repositorio.uni.edu.co»)
    name: str | None  # nombre de la revista o el repositorio, si la fuente lo da
    version: str | None  # «versión publicada», «versión aceptada»…, si la fuente lo da


@dataclass(frozen=True)
class SourceResult:
    source: str  # clave de SOURCE_NAMES
    source_id: str  # identificador en la fuente (W123 en OpenAlex)
    rank: int  # puesto en el orden de la fuente (1 = el primero)
    title: str | None
    authors: tuple[str, ...]
    more_authors: int  # autores que no se listan
    year: int | None
    venue: str | None  # revista, repositorio u organismo
    doc_type: str | None
    language: str | None
    doi: str | None  # normalizado: «10.1234/abc», en minúsculas
    access: Access
    url: str | None  # página del documento en la fuente o en la editorial (o el DOI)
    free_url: str | None  # copia gratuita, si la fuente la conoce
    doc_group: str | None = None  # grupo de tipo de documento (solo el Banco Mundial: worldbank.GROUP_LABELS)
    other_copies: tuple[Copy, ...] = ()  # otras copias abiertas, sin la de free_url ni la de url
    publisher_url: str | None = None  # página de la editorial, si la fuente la da aparte de url (ERIC)
    snippet: str | None = None  # fragmento corto de la página (solo la búsqueda web; nunca el texto completo)
    published: str | None = None  # fecha de publicación «AAAA-MM-DD», si el buscador web la da

    @property
    def doi_url(self) -> str | None:
        return f"https://doi.org/{self.doi}" if self.doi else None


@dataclass(frozen=True)
class SourcePage:
    source: str
    total: int | None  # resultados que la fuente dice tener (None si no lo dice)
    results: tuple[SourceResult, ...]
    provider: str | None = None  # búsqueda web: buscador que respondió («tavily» o «brave»)


_DOI = re.compile(r"^(?:https?://(?:dx\.)?doi\.org/|doi:)?\s*(10\.\d{4,9}/\S+)$", re.IGNORECASE)


def normalize_doi(raw: str | None) -> str | None:
    """«https://doi.org/10.1234/ABC» → «10.1234/abc»; None si no es un DOI."""
    if not raw:
        return None
    match = _DOI.match(raw.strip())
    return match.group(1).lower() if match else None


def web_url(raw: object) -> str | None:
    """Solo enlaces http(s) con servidor: nada de javascript:, ftp: ni rutas sueltas."""
    if not isinstance(raw, str):
        return None
    value = raw.strip()
    parts = urlsplit(value)
    return value if parts.scheme in ("http", "https") and parts.netloc else None


def host_of(url: str) -> str:
    host = urlsplit(url).hostname or ""
    return host[4:] if host.startswith("www.") else host


def clean_text(raw: object) -> str | None:
    if not isinstance(raw, str):
        return None
    value = " ".join(raw.split())
    return value or None
