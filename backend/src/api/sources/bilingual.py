"""Resultados de las dos versiones de la búsqueda, español e inglés (CLAUDE.md §19, tarea 3).

- En cada fuente se alternan los resultados de cada idioma (es 1, en 1, es 2, en 2…), en el orden de
  ``languages``: así los dos idiomas salen arriba, no todo el español antes que el inglés.
- El mismo registro (misma fuente y mismo identificador) encontrado con las dos versiones se muestra
  una sola vez, en el primer puesto en que salió, y ``found_with`` dice con cuáles se encontró
  («encontrado en español y en inglés»).
- Registros distintos que pueden ser la misma obra no se unen aquí: los marca
  :func:`api.sources.duplicates.label_duplicates`, igual que con un solo idioma. Esa marca compara
  títulos y DOI, así que no ve el mismo trabajo publicado en dos idiomas con títulos distintos.
"""

from __future__ import annotations

from itertools import zip_longest

from api.sources.model import SourcePage

Key = tuple[str, str]  # (fuente, identificador en la fuente)


def merge_languages(
    pages_by_language: dict[str, list[SourcePage]],
    *,
    languages: tuple[str, ...] = ("es", "en"),
    sources: tuple[str, ...],
) -> tuple[list[SourcePage], dict[Key, tuple[str, ...]]]:
    """Una página por fuente (en el orden de ``sources``) y, por registro, los idiomas que lo encontraron.

    El total de cada página nueva es el de la primera versión que respondió (para el detalle por idioma,
    ver el estado de cada fuente)."""
    found: dict[Key, list[str]] = {}
    merged: list[SourcePage] = []
    for source in sources:
        per_language = [
            (lang, page)
            for lang in languages
            for page in pages_by_language.get(lang, [])
            if page.source == source
        ]
        if not per_language:
            continue
        results = []
        columns = [[(lang, r) for r in page.results] for lang, page in per_language]
        for row in zip_longest(*columns):
            for item in row:
                if item is None:
                    continue
                lang, result = item
                key = (result.source, result.source_id)
                if key in found and lang not in found[key]:
                    found[key].append(lang)  # el mismo registro con la otra versión: una sola vez
                    continue
                found.setdefault(key, [lang])
                results.append(result)  # dentro de un mismo idioma no se quita nada (como antes)
        merged.append(SourcePage(source=source, total=per_language[0][1].total, results=tuple(results)))
    return merged, {key: tuple(sorted(langs, key=languages.index)) for key, langs in found.items()}
