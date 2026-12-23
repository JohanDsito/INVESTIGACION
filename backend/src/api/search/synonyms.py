"""Reconoce en la consulta los términos de la lista de sinónimos (tarea 5 del Paso 3, CLAUDE.md §14).

- Se comparan con ``f_norm_term`` (sin tildes, minúsculas, espacios simples), la misma
  normalización que impide repetir un término en su grupo.
- Entre las palabras sueltas gana la coincidencia más larga, de izquierda a derecha:
  "calidad de la educación" antes que "calidad". La puntuación pegada a una palabra
  ("calidad,") no cuenta.
- Una frase entre comillas se expande solo si toda ella es un término; los términos que
  haya dentro de una frase más larga no se expanden (cambiarían la frase).
- Las palabras excluidas (``-palabra``) no se expanden: el menos excluye solo lo escrito.
- Un término que está en varios grupos recibe los sinónimos de todos, sin repetir.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import psycopg

_EDGE_PUNCTUATION = re.compile(r"^[^\w]+|[^\w]+$")


@dataclass(frozen=True)
class Expansion:
    written: str  # el término tal como se escribió
    added: tuple[str, ...]  # sinónimos añadidos, tal como están en la lista
    quoted: bool = False  # se escribió entre comillas


@dataclass(frozen=True)
class SynonymSplit:
    words: tuple[str, ...]  # palabras sueltas que no son parte de ningún término
    phrases: tuple[str, ...]  # frases que no son un término
    expansions: tuple[Expansion, ...]


def find_synonyms(conn: psycopg.Connection, words: str, phrases: tuple[str, ...]) -> SynonymSplit:
    tokens = [_EDGE_PUNCTUATION.sub("", t) for t in words.split()]
    (norm_tokens, norm_phrases) = conn.execute(
        "SELECT ARRAY(SELECT coalesce(f_norm_term(t), '') FROM unnest(%(t)s::text[]) WITH ORDINALITY AS u(t, i) ORDER BY i), "
        "       ARRAY(SELECT coalesce(f_norm_term(p), '') FROM unnest(%(p)s::text[]) WITH ORDINALITY AS u(p, i) ORDER BY i)",
        {"t": tokens, "p": list(phrases)},
    ).fetchone()

    candidates = {p for p in norm_phrases if p}
    for i in range(len(norm_tokens)):
        for j in range(i + 1, len(norm_tokens) + 1):
            if not norm_tokens[j - 1]:
                break  # una ficha sin letras corta la secuencia
            candidates.add(" ".join(norm_tokens[i:j]))
    synonyms = _synonyms_of(conn, sorted(candidates)) if candidates else {}

    expansions: list[Expansion] = []
    rest_words: list[str] = []
    i = 0
    while i < len(tokens):
        for j in range(len(tokens), i, -1):  # la coincidencia más larga primero
            key = " ".join(norm_tokens[i:j])
            if all(norm_tokens[i:j]) and key in synonyms:
                expansions.append(Expansion(" ".join(tokens[i:j]), synonyms[key]))
                i = j
                break
        else:
            if tokens[i]:
                rest_words.append(tokens[i])
            i += 1

    rest_phrases: list[str] = []
    for phrase, norm in zip(phrases, norm_phrases):
        if norm in synonyms:
            expansions.append(Expansion(phrase, synonyms[norm], quoted=True))
        else:
            rest_phrases.append(phrase)
    return SynonymSplit(tuple(rest_words), tuple(rest_phrases), tuple(expansions))


def _synonyms_of(conn: psycopg.Connection, candidates: list[str]) -> dict[str, tuple[str, ...]]:
    """Para cada candidato que es un término: los demás términos de sus grupos, sin repetir."""
    out: dict[str, list[str]] = {}
    seen: dict[str, set[str]] = {}
    for key, term, norm in conn.execute(
        """
        SELECT f_norm_term(t1.term), t2.term, f_norm_term(t2.term)
        FROM synonym_terms t1
        JOIN synonym_terms t2 ON t2.group_id = t1.group_id
        WHERE f_norm_term(t1.term) = ANY(%s)
        ORDER BY t1.group_id, t2.id
        """,
        (candidates,),
    ):
        out.setdefault(key, [])
        done = seen.setdefault(key, {key})
        if norm not in done:
            done.add(norm)
            out[key].append(term)
    return {key: tuple(terms) for key, terms in out.items() if terms}
