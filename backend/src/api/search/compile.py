"""Convierte una consulta interpretada (:class:`ParsedQuery`) en condiciones SQL.

El análisis de palabras lo hace PostgreSQL con el mismo analizador del índice
(``es_tsquery``, ``es_query_words``, ``es_phrase_words``). Resultado:

- ``tsquery``: todas las palabras con contenido (sueltas y de frases) en AND, menos las
  excluidas; es lo que usa el índice GIN para encontrar candidatos;
- ``phrases``: cada frase, que además debe aparecer seguida (``es_phrase_count``);
- ``excluded_phrases``: frases que no deben aparecer;
- ``rank_lexemes`` / ``rank_word_of``: raíces para ordenar con ``es_rank`` y resaltar;
- ``exact_words``: las palabras con contenido tal como se escribieron (sin mayúsculas ni
  tildes), para desempatar: a igual relevancia va primero el fragmento que las contiene;
- ``positive_text``: palabras y frases buscadas, tal como se escribieron, para la búsqueda
  aproximada por trigramas;
- ``excluded_tsquery``: las palabras excluidas en OR (o ``None``), para aplicar las
  exclusiones también a la búsqueda aproximada.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import psycopg
from psycopg import sql

from .query import ParsedQuery


class QueryError(Exception):
    """Consulta que no se puede buscar; el mensaje se muestra al usuario tal cual."""


@dataclass(frozen=True)
class Phrase:
    text: str
    lexemes: tuple[str, ...]
    word_of: tuple[int, ...]
    offsets: tuple[int, ...]


@dataclass(frozen=True)
class CompiledQuery:
    parsed: ParsedQuery
    tsquery: str
    rank_lexemes: tuple[str, ...]
    rank_word_of: tuple[int, ...]
    exact_words: tuple[str, ...]
    phrases: tuple[Phrase, ...]
    excluded_phrases: tuple[Phrase, ...]
    warnings: tuple[str, ...]
    positive_text: str = ""
    excluded_tsquery: str | None = None


def _phrase(conn: psycopg.Connection, text: str) -> Phrase:
    lexemes, word_of, offsets = conn.execute(
        "SELECT lexemes, word_of, offsets FROM es_phrase_words(%s)", (text,)
    ).fetchone()
    return Phrase(text, tuple(lexemes), tuple(word_of), tuple(offsets))


def compile_query(conn: psycopg.Connection, parsed: ParsedQuery) -> CompiledQuery:
    if parsed.is_empty:
        raise QueryError("Escribe al menos una palabra para buscar (las exclusiones solas no bastan).")
    warnings = list(parsed.warnings)

    positive = " ".join([parsed.words, *parsed.phrases]).strip()
    tsquery, lexemes, word_of = conn.execute(
        "SELECT es_tsquery(%(t)s)::text, q.lexemes, q.word_of "
        "FROM es_query_words(regexp_split_to_array(%(t)s, '\\s+')) AS q",
        {"t": positive},
    ).fetchone()
    if not tsquery:
        raise QueryError(
            "La búsqueda solo tiene palabras vacías (de, la, el…). Añade alguna palabra con contenido."
        )

    (exact,) = conn.execute(
        "SELECT coalesce(array_agg(DISTINCT f_unaccent(lower(w)) ORDER BY f_unaccent(lower(w))), '{}') "
        "FROM unnest(%s::text[]) AS w WHERE numnode(es_tsquery(w)) > 0",
        (re.findall(r"\w+", positive),),
    ).fetchone()

    phrases = []
    for text in parsed.phrases:
        phrase = _phrase(conn, text)
        if phrase.offsets:
            phrases.append(phrase)
        else:
            warnings.append(f"Se ignoró la frase «{text}»: solo tiene palabras vacías.")

    excluded_tsquery = None
    for word in parsed.excluded_words:
        combined, any_excluded, empty = conn.execute(
            "SELECT (%(q)s::tsquery && !!es_tsquery(%(w)s))::text, "
            "(coalesce(%(x)s::tsquery, ''::tsquery) || es_tsquery(%(w)s))::text, "
            "numnode(es_tsquery(%(w)s)) = 0",
            {"q": tsquery, "w": word, "x": excluded_tsquery},
        ).fetchone()
        if empty:
            warnings.append(f"Se ignoró la exclusión de «{word}»: es una palabra vacía.")
        else:
            tsquery, excluded_tsquery = combined, any_excluded

    excluded_phrases = []
    for text in parsed.excluded_phrases:
        phrase = _phrase(conn, text)
        if phrase.offsets:
            excluded_phrases.append(phrase)
        else:
            warnings.append(f"Se ignoró la exclusión de «{text}»: solo tiene palabras vacías.")

    return CompiledQuery(
        parsed=parsed,
        tsquery=tsquery,
        rank_lexemes=tuple(lexemes),
        rank_word_of=tuple(word_of),
        exact_words=tuple(exact),
        phrases=tuple(phrases),
        excluded_phrases=tuple(excluded_phrases),
        warnings=tuple(warnings),
        positive_text=positive,
        excluded_tsquery=excluded_tsquery,
    )


def _phrase_count(phrase: Phrase, column: sql.Composable) -> sql.Composed:
    return sql.SQL("es_phrase_count({}, {}::text[], {}::integer[], {}::integer[])").format(
        column,
        sql.Literal(list(phrase.lexemes)),
        sql.Literal(list(phrase.word_of)),
        sql.Literal(list(phrase.offsets)),
    )


def match_condition(query: CompiledQuery, column: sql.Composable) -> sql.Composed:
    """Condición booleana: el texto de ``column`` cumple la consulta.

    La primera parte (``es_tsvector(column) @@ tsquery`` con la consulta como constante) es
    la que puede usar el índice GIN; las frases se comprueban después sobre esos candidatos.
    """
    parts = [
        sql.SQL("es_tsvector({}) @@ {}::tsquery").format(column, sql.Literal(query.tsquery))
    ]
    for phrase in query.phrases:
        parts.append(sql.SQL("{} > 0").format(_phrase_count(phrase, column)))
    parts.extend(_excluded_phrase_conditions(query, column))
    return sql.SQL("({})").format(sql.SQL(" AND ").join(parts))


def _excluded_phrase_conditions(query: CompiledQuery, column: sql.Composable) -> list[sql.Composed]:
    return [
        sql.SQL("NOT (es_tsvector({}) @@ es_tsquery({}) AND {} > 0)").format(
            column, sql.Literal(phrase.text), _phrase_count(phrase, column)
        )
        for phrase in query.excluded_phrases
    ]


def exclusion_condition(query: CompiledQuery, column: sql.Composable) -> sql.Composable:
    """Condición booleana: el texto de ``column`` no tiene ninguna palabra ni frase excluida.

    En la búsqueda por palabras las exclusiones ya van dentro de ``match_condition``; esta
    condición sirve para la búsqueda aproximada, que no usa el ``tsquery``.
    """
    parts = []
    if query.excluded_tsquery:
        parts.append(
            sql.SQL("NOT (es_tsvector({}) @@ {}::tsquery)").format(column, sql.Literal(query.excluded_tsquery))
        )
    parts.extend(_excluded_phrase_conditions(query, column))
    if not parts:
        return sql.SQL("true")
    return sql.SQL("({})").format(sql.SQL(" AND ").join(parts))
