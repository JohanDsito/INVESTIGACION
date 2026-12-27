"""Posibles duplicados entre los resultados de las fuentes (CLAUDE.md §17; decisión del 27 dic. 2026).

**Nada se une ni se esconde.** Cada registro de cada fuente es un resultado, numerado en el orden en que
se muestra. Los que se parecen a uno anterior llevan una marca con el motivo y el número de ese resultado,
y se muestran justo debajo de él, para compararlos. El investigador decide qué hacer con ellos.

- **Orden:** las fuentes se alternan (el 1.º de cada una, luego el 2.º…), cada una en su propio orden de
  relevancia: sus puntajes no se pueden comparar entre sí.
- **Motivos**, del más seguro al menos seguro (gana el más seguro; a igualdad, el primer resultado):
  - ``same_doi``: el mismo DOI;
  - ``same_title_year``: el mismo título (sin mayúsculas, tildes ni signos) y el mismo año;
  - ``same_title``: el mismo título, y uno de los dos sin año (solo títulos de 6 palabras o más);
  - ``other_version``: título igual o casi igual, pero DOI distinto (puede ser un preprint y el artículo);
  - ``similar_title``: solo cambian artículos o preposiciones («Calidad…» / «La calidad…»);
  - ``title_prefix``: un título es el comienzo del otro (p. ej., sin subtítulo), con 4 palabras con
    contenido o más en el corto.
- Los dos últimos y ``other_version`` exigen el mismo año (o un año ausente y 6 palabras o más).
- **Por qué palabras y no un porcentaje de letras:** medido con títulos reales, «básica primaria» frente a
  «básica y media» se parecen un 91 % letra a letra, y «…on Crime» frente a «…on Violence» un 93 %; son
  trabajos distintos. Aquí cambiar una sola palabra con contenido basta para que no se marque.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from itertools import zip_longest

from api.sources.model import SourcePage, SourceResult

_WORD = re.compile(r"\w+")
MIN_WORDS_WITHOUT_YEAR = 6
MIN_CONTENT_WORDS_PREFIX = 4

# Artículos, preposiciones y conjunciones (español, inglés, francés y portugués), sin tildes.
STOPWORDS = frozenset(
    """
    a al con de del e el en la las lo los o para por u un una unos unas y
    an and at by for from in of on or the to with
    au aux d des du et l le les sur
    da das do dos na nas no nos um uma
    """.split()
)

REASONS = ("same_doi", "same_title_year", "same_title", "other_version", "similar_title", "title_prefix")
REASON_LABELS = {
    "same_doi": "mismo DOI",
    "same_title_year": "mismo título y año",
    "same_title": "mismo título (uno de los dos sin año)",
    "other_version": "título igual o casi igual con DOI distinto: puede ser otra versión",
    "similar_title": "título casi igual (solo cambian artículos o preposiciones)",
    "title_prefix": "un título es el comienzo del otro (p. ej., sin subtítulo)",
}


def normalize_title(title: str | None) -> str:
    if not title:
        return ""
    plain = "".join(c for c in unicodedata.normalize("NFKD", title.casefold()) if not unicodedata.combining(c))
    return " ".join(_WORD.findall(plain))


@dataclass(frozen=True)
class Duplicate:
    of: int
    reason: str


@dataclass(frozen=True)
class Listed:
    number: int
    result: SourceResult
    duplicate: Duplicate | None


def duplicate_label(d: Duplicate) -> str:
    return REASON_LABELS[d.reason]


@dataclass(frozen=True)
class _Title:
    words: tuple[str, ...]
    content: tuple[str, ...]

    @classmethod
    def of(cls, title: str | None) -> _Title:
        words = tuple(normalize_title(title).split())
        return cls(words, tuple(w for w in words if w not in STOPWORDS))


def _years_match(a: SourceResult, b: SourceResult, shorter_words: int) -> bool:
    if a.year is not None and b.year is not None:
        return a.year == b.year
    return shorter_words >= MIN_WORDS_WITHOUT_YEAR


def _reason(head: SourceResult, ht: _Title, r: SourceResult, rt: _Title) -> str | None:
    if head.doi and r.doi and head.doi == r.doi:
        return "same_doi"
    if not ht.words or not rt.words:
        return None
    shorter = min(len(ht.words), len(rt.words))
    if not _years_match(head, r, shorter):
        return None
    if ht.words == rt.words:
        title = "same_title_year" if head.year is not None and r.year is not None else "same_title"
    elif ht.content and ht.content == rt.content:
        title = "similar_title"
    else:
        short, long_ = sorted((ht.content, rt.content), key=len)
        if len(short) >= MIN_CONTENT_WORDS_PREFIX and long_[: len(short)] == short:
            title = "title_prefix"
        else:
            return None
    if head.doi and r.doi:
        return "other_version"
    return title


def label_duplicates(pages: list[SourcePage]) -> list[Listed]:
    """Todos los resultados, alternando fuentes, cada posible duplicado justo debajo de su parecido."""
    order = [r for row in zip_longest(*(p.results for p in pages)) for r in row if r is not None]
    titles = [_Title.of(r.title) for r in order]
    heads: list[int] = []
    members: dict[int, list[tuple[int, str]]] = {}
    for i, r in enumerate(order):
        best: tuple[int, int, str] | None = None
        for h in heads:
            reason = _reason(order[h], titles[h], r, titles[i])
            if reason is not None:
                key = (REASONS.index(reason), h, reason)
                if best is None or key < best:
                    best = key
        if best is None:
            heads.append(i)
            members[i] = []
        else:
            members[best[1]].append((i, best[2]))
    listed: list[Listed] = []
    for h in heads:
        head_number = len(listed) + 1
        listed.append(Listed(head_number, order[h], None))
        for i, reason in members[h]:
            listed.append(Listed(len(listed) + 1, order[i], Duplicate(head_number, reason)))
    return listed
