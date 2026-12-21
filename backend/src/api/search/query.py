"""Intérprete de consultas del buscador.

Sintaxis (aprobada en CLAUDE.md §14):
- palabras sueltas: deben aparecer todas (AND), con sus variantes (tildes, singular/plural);
- ``"frase exacta"`` entre comillas (rectas, “curvas” o «latinas»): las palabras seguidas;
  las palabras vacías ("de", "la") cuentan como hueco de una posición;
- ``-palabra`` o ``-"frase"`` excluye. El guion dentro de una palabra ("socio-económico")
  no excluye. No hay operador "O": los sinónimos cubren ese caso (tarea 5).

Este módulo solo separa las partes del texto; las palabras las analiza PostgreSQL con el
mismo analizador del índice (ver :mod:`api.search.compile`).
"""

from __future__ import annotations

from dataclasses import dataclass

OPEN_QUOTES = '"“«'
CLOSE_QUOTES = '"”»'


@dataclass(frozen=True)
class ParsedQuery:
    words: str  # palabras sueltas, separadas por un espacio
    phrases: tuple[str, ...] = ()
    excluded_words: tuple[str, ...] = ()
    excluded_phrases: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()

    @property
    def is_empty(self) -> bool:
        """Sin nada que buscar (solo exclusiones también cuenta como vacía)."""
        return not self.words and not self.phrases


def _clean(text: str) -> str:
    return " ".join(text.split())


def parse_query(text: str) -> ParsedQuery:
    words: list[str] = []
    phrases: list[str] = []
    excluded_words: list[str] = []
    excluded_phrases: list[str] = []
    warnings: list[str] = []

    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch.isspace():
            i += 1
            continue
        excluded = False
        if ch == "-" and (i == 0 or text[i - 1].isspace()):
            if i + 1 >= n or text[i + 1].isspace():
                i += 1  # guion suelto: se ignora
                continue
            excluded = True
            i += 1
            ch = text[i]
        if ch in OPEN_QUOTES:
            end = next((j for j in range(i + 1, n) if text[j] in CLOSE_QUOTES), None)
            if end is None:
                warnings.append("Faltan las comillas de cierre: el resto se buscó como frase.")
                end = n
            phrase = _clean(text[i + 1 : end])
            if phrase:
                (excluded_phrases if excluded else phrases).append(phrase)
            i = end + 1
            continue
        # Una palabra: hasta el siguiente espacio o comilla de apertura.
        j = i
        while j < n and not text[j].isspace() and text[j] not in OPEN_QUOTES:
            j += 1
        token = text[i:j]
        (excluded_words if excluded else words).append(token)
        i = j

    return ParsedQuery(
        words=_clean(" ".join(words)),
        phrases=tuple(phrases),
        excluded_words=tuple(excluded_words),
        excluded_phrases=tuple(excluded_phrases),
        warnings=tuple(warnings),
    )
