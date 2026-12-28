"""Reconoce en la consulta los términos de la lista de sinónimos (tarea 5 del Paso 3, CLAUDE.md §14).

- Se comparan con ``f_norm_term`` (sin tildes, minúsculas, espacios simples), la misma
  normalización que impide repetir un término en su grupo.
- Singular y plural: cada palabra escrita coincide también sin su "-s" o "-es" finales
  ("calidades" → "calidad", "instituciones" → "institución", "rendimientos escolares" →
  "rendimiento escolar"). Sin raíces: "educativa" no activa "educación" (decisión del
  23 dic. 2026). Solo en ese sentido: "calidad" no activa un término "calidades".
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

    terms = _terms(conn) if (any(norm_tokens) or any(norm_phrases)) else {}
    by_length: dict[int, list[tuple[str, ...]]] = {}
    for key in terms:
        by_length.setdefault(len(key), []).append(key)

    def match(words: list[str]) -> str | None:
        """El término (normalizado) que coincide con ``words``, admitiendo plurales."""
        if tuple(words) in terms:
            return terms[tuple(words)]  # tal cual, antes que como plural de otro término
        for key in by_length.get(len(words), ()):
            if all(_same_or_plural(w, t) for w, t in zip(words, key)):
                return terms[key]
        return None

    found: list[tuple[Expansion, str]] = []  # (expansión, término normalizado)
    rest_words: list[str] = []
    i = 0
    while i < len(tokens):
        for j in range(len(tokens), i, -1):  # la coincidencia más larga primero
            key = match(norm_tokens[i:j]) if all(norm_tokens[i:j]) else None
            if key is not None:
                found.append((Expansion(" ".join(tokens[i:j]), ()), key))
                i = j
                break
        else:
            if tokens[i]:
                rest_words.append(tokens[i])
            i += 1

    rest_phrases: list[str] = []
    for phrase, norm in zip(phrases, norm_phrases):
        key = match(norm.split()) if norm else None
        if key is not None:
            found.append((Expansion(phrase, (), quoted=True), key))
        else:
            rest_phrases.append(phrase)

    synonyms = _synonyms_of(conn, sorted({key for _, key in found})) if found else {}
    expansions = []
    for expansion, key in found:
        if synonyms.get(key):
            expansions.append(Expansion(expansion.written, synonyms[key], expansion.quoted))
        elif expansion.quoted:
            rest_phrases.append(expansion.written)  # término sin sinónimos: queda como estaba
        else:
            rest_words.extend(expansion.written.split())
    return SynonymSplit(tuple(rest_words), tuple(rest_phrases), tuple(expansions))


def _same_or_plural(word: str, term_word: str) -> bool:
    """``word`` es ``term_word`` o su plural en "-s" / "-es" (ya normalizadas, sin tildes)."""
    return word == term_word or (
        len(term_word) > 0
        and (word == term_word + "s" or word == term_word + "es")
    )


def _terms(conn: psycopg.Connection) -> dict[tuple[str, ...], str]:
    """Los términos que tienen algún sinónimo, normalizados y partidos en palabras.

    Uno sin sinónimos no se reconoce, para que no tape a uno más corto que sí los tiene.
    """
    return {
        tuple(norm.split()): norm
        for (norm,) in conn.execute(
            """
            SELECT DISTINCT f_norm_term(t.term) FROM synonym_terms t
            JOIN synonym_groups g ON g.id = t.group_id AND g.deleted_at IS NULL
            WHERE t.deleted_at IS NULL
              AND EXISTS (SELECT 1 FROM synonym_terms o
                          WHERE o.group_id = t.group_id AND o.deleted_at IS NULL
                            AND f_norm_term(o.term) <> f_norm_term(t.term))
            """
        )
    }


def _synonyms_of(conn: psycopg.Connection, candidates: list[str]) -> dict[str, tuple[str, ...]]:
    """Para cada candidato que es un término: los demás términos de sus grupos, sin repetir."""
    out: dict[str, list[str]] = {}
    seen: dict[str, set[str]] = {}
    for key, term, norm in conn.execute(
        """
        SELECT f_norm_term(t1.term), t2.term, f_norm_term(t2.term)
        FROM synonym_terms t1
        JOIN synonym_groups g ON g.id = t1.group_id AND g.deleted_at IS NULL
        JOIN synonym_terms t2 ON t2.group_id = t1.group_id AND t2.deleted_at IS NULL
        WHERE f_norm_term(t1.term) = ANY(%s) AND t1.deleted_at IS NULL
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
