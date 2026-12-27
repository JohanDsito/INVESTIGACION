"""Rangos de páginas del PDF escritos a mano («95-119,290»), para forzar el OCR en ellas.

Siempre páginas **del PDF** (desde 1), nunca impresas. Los rangos se ordenan y los que se tocan o se
solapan se unen, para que la misma elección dé siempre la misma configuración.
"""

from __future__ import annotations

import re

_RANGE = re.compile(r"^(\d+)(?:-(\d+))?$")
_DASHES = str.maketrans({"\u2013": "-", "\u2014": "-", "\u2212": "-"})

Ranges = tuple[tuple[int, int], ...]


class PageRangeError(ValueError):
    """Los rangos de páginas no son válidos (mensaje en español)."""


def parse_page_ranges(text: str) -> Ranges:
    if not text.strip():
        raise PageRangeError("No se indicó ninguna página (ej.: 95-119,290).")
    ranges: list[tuple[int, int]] = []
    for part in text.translate(_DASHES).split(","):
        item = "".join(part.split())
        match = _RANGE.match(item)
        if match is None:
            raise PageRangeError(f"«{item}» no es una página ni un rango de páginas (ej.: 95-119,290).")
        start = int(match.group(1))
        end = int(match.group(2) or start)
        if start < 1:
            raise PageRangeError("Las páginas del PDF empiezan en 1.")
        if end < start:
            raise PageRangeError(f"El rango «{item}» va hacia atrás: escriba primero la página menor.")
        ranges.append((start, end))
    return merge_ranges(ranges)


def merge_ranges(ranges) -> Ranges:
    merged: list[list[int]] = []
    for start, end in sorted(ranges):
        if merged and start <= merged[-1][1] + 1:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return tuple((a, b) for a, b in merged)


def ranges_to_pages(ranges: Ranges) -> frozenset[int]:
    return frozenset(n for start, end in ranges for n in range(start, end + 1))


def check_ranges(ranges: Ranges, page_count: int) -> None:
    for _, end in ranges:
        if end > page_count:
            raise PageRangeError(f"La página {end} no existe: el PDF tiene {page_count} páginas.")
