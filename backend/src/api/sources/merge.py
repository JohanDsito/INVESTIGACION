"""Unión de resultados de varias fuentes (CLAUDE.md §17, tarea 3).

- **Orden:** las fuentes se alternan (el 1.º de cada una, luego el 2.º…), cada una en su propio orden de
  relevancia: sus puntajes no se pueden comparar entre sí.
- **Duplicados:** el mismo DOI, o el mismo título (sin mayúsculas, tildes ni signos) y el mismo año. Un
  título sin año solo se une si es largo (6 palabras o más). Dos DOI distintos nunca se unen.
- **Misma fuente:** por título solo se unen dos registros de la misma fuente si esa fuente está en
  `TITLE_DUPLICATES_WITHIN` (OpenAlex, que a veces indexa el mismo trabajo dos veces). En el Banco
  Mundial, dos identificadores con el mismo título y año son documentos distintos (p. ej., planes de
  compras sucesivos de un proyecto): se muestran aparte (decisión del 27 dic. 2026).
- Al unir, el acceso es el mejor de los registros («Gratis» antes que «Versión gratuita legal»…) con su
  enlace gratuito; los demás campos, del primero que los tenga.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from itertools import zip_longest

from api.sources.model import Access, SourcePage, SourceResult

_WORD = re.compile(r"\w+")
MIN_WORDS_WITHOUT_YEAR = 6
TITLE_DUPLICATES_WITHIN = frozenset({"openalex"})
_ACCESS_ORDER = (Access.FREE, Access.LEGAL_FREE_COPY, Access.PAID, Access.NO_KNOWN_FREE_COPY)


def normalize_title(title: str | None) -> str:
    if not title:
        return ""
    plain = "".join(c for c in unicodedata.normalize("NFKD", title.casefold()) if not unicodedata.combining(c))
    return " ".join(_WORD.findall(plain))


@dataclass(frozen=True)
class Found:
    source: str
    source_id: str
    url: str | None


@dataclass
class MergedResult:
    title: str | None
    authors: tuple[str, ...]
    more_authors: int
    year: int | None
    venue: str | None
    doc_type: str | None
    language: str | None
    doi: str | None
    access: Access
    url: str | None
    free_url: str | None
    found_in: list[Found] = field(default_factory=list)

    @property
    def doi_url(self) -> str | None:
        return f"https://doi.org/{self.doi}" if self.doi else None


def _title_key(r: SourceResult) -> tuple | None:
    words = normalize_title(r.title)
    if not words:
        return None
    if r.year is None and len(words.split()) < MIN_WORDS_WITHOUT_YEAR:
        return None
    return ("title", words, r.year)


def _other_record_of_its_source(m: MergedResult, r: SourceResult) -> bool:
    """Verdadero si `m` ya tiene otro documento de la misma fuente que no se une por título."""
    if r.source in TITLE_DUPLICATES_WITHIN:
        return False
    return any(f.source == r.source and f.source_id != r.source_id for f in m.found_in)


def _absorb(m: MergedResult, r: SourceResult) -> None:
    m.found_in.append(Found(r.source, r.source_id, r.url))
    for name in ("title", "year", "venue", "doc_type", "language", "doi", "url"):
        if getattr(m, name) is None:
            setattr(m, name, getattr(r, name))
    if not m.authors:
        m.authors, m.more_authors = r.authors, r.more_authors
    if _ACCESS_ORDER.index(r.access) < _ACCESS_ORDER.index(m.access):
        m.access, m.free_url = r.access, r.free_url
    elif r.access is m.access and m.free_url is None:
        m.free_url = r.free_url


def merge(pages: list[SourcePage]) -> list[MergedResult]:
    order = [r for row in zip_longest(*(p.results for p in pages)) for r in row if r is not None]
    merged: list[MergedResult] = []
    by_key: dict[tuple, MergedResult] = {}
    for r in order:
        doi_key = ("doi", r.doi) if r.doi else None
        title_key = _title_key(r)
        target = by_key.get(doi_key) if doi_key else None
        if target is None and title_key:
            candidate = by_key.get(title_key)
            if (
                candidate is not None
                and not (candidate.doi and r.doi and candidate.doi != r.doi)
                and not _other_record_of_its_source(candidate, r)
            ):
                target = candidate
        if target is None:
            target = MergedResult(None, (), 0, None, None, None, None, None, r.access, None, r.free_url)
            merged.append(target)
        _absorb(target, r)
        for key in (doi_key, title_key, ("doi", target.doi) if target.doi else None):
            if key and key not in by_key:
                by_key[key] = target
    return merged
