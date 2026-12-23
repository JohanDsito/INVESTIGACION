"""Convierte una consulta interpretada (:class:`ParsedQuery`) en condiciones SQL.

El análisis de palabras lo hace PostgreSQL con el mismo analizador del índice
(``es_tsquery``, ``es_query_words``, ``es_phrase_words``). Resultado:

- ``tsquery``: todas las palabras con contenido (sueltas y de frases) en AND, menos las
  excluidas; es lo que usa el índice GIN para encontrar candidatos. Un término de la lista de
  sinónimos entra como (lo escrito OR sinónimo 1 OR …);
- ``phrases``: cada frase, que además debe aparecer seguida (``es_phrase_count``);
- ``clauses``: los términos con sinónimos; se cumplen si se cumple alguna alternativa (los
  sinónimos de varias palabras, como frase);
- ``excluded_phrases``: frases que no deben aparecer;
- ``rank_*``: raíces para ordenar con ``es_rank_groups`` y resaltar (palabra, alternativa,
  cláusula, peso de la cláusula y factor de la alternativa: 1 para lo escrito y
  ``synonym_weight`` para un sinónimo; sin sinónimos, cada palabra es su propia cláusula);
- ``expansions``: qué sinónimos se añadieron, para mostrarlo ("también se buscó…");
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
from .synonyms import Expansion, find_synonyms


SYNONYM_WEIGHT = 0.7  # peso de un sinónimo frente a lo escrito (decisión del 23 dic. 2026)


class QueryError(Exception):
    """Consulta que no se puede buscar; el mensaje se muestra al usuario tal cual."""


@dataclass(frozen=True)
class Phrase:
    text: str
    lexemes: tuple[str, ...]
    word_of: tuple[int, ...]
    offsets: tuple[int, ...]


@dataclass(frozen=True)
class Alternative:
    text: str
    tsquery: str
    phrase: Phrase | None  # si debe aparecer seguida (frase con dos o más palabras con contenido)


@dataclass(frozen=True)
class Clause:
    """Un término con sus sinónimos: se cumple si se cumple alguna alternativa (la primera es lo escrito)."""

    alternatives: tuple[Alternative, ...]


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
    clauses: tuple[Clause, ...] = ()
    expansions: tuple[Expansion, ...] = ()
    rank_alt_of: tuple[int, ...] = ()
    rank_clause_of: tuple[int, ...] = ()
    rank_weight_of: tuple[float, ...] = ()
    rank_factor_of: tuple[float, ...] = ()

    @property
    def notes(self) -> tuple[str, ...]:
        """Qué se añadió a la búsqueda, para mostrarlo junto a los resultados."""
        return tuple(
            f"«{e.written}»: también se buscó " + ", ".join(f"«{t}»" for t in e.added) + "."
            for e in self.expansions
        )


def _phrase(conn: psycopg.Connection, text: str) -> Phrase:
    lexemes, word_of, offsets = conn.execute(
        "SELECT lexemes, word_of, offsets FROM es_phrase_words(%s)", (text,)
    ).fetchone()
    return Phrase(text, tuple(lexemes), tuple(word_of), tuple(offsets))


def _alternative(conn: psycopg.Connection, text: str, as_phrase: bool) -> Alternative | None:
    (tsquery,) = conn.execute("SELECT es_tsquery(%s)::text", (text,)).fetchone()
    if not tsquery:
        return None  # solo palabras vacías
    phrase = _phrase(conn, text) if as_phrase else None
    if phrase is not None and len(phrase.offsets) < 2:
        phrase = None  # una sola palabra con contenido: no hace falta comprobar que vaya seguida
    return Alternative(text, tsquery, phrase)


def _clauses(conn: psycopg.Connection, expansions) -> tuple[list[Clause], list[Expansion], list[str]]:
    """Cláusulas de los términos con sinónimos. Devuelve también lo que no se pudo expandir."""
    clauses, kept, plain = [], [], []
    for e in expansions:
        written = _alternative(conn, e.written, e.quoted)
        if written is None:
            plain.append(f'"{e.written}"' if e.quoted else e.written)
            continue
        alternatives = [written]
        for term in e.added:
            alt = _alternative(conn, term, len(term.split()) > 1)
            if alt is not None:
                alternatives.append(alt)
        clauses.append(Clause(tuple(alternatives)))
        kept.append(e)
    return clauses, kept, plain


def _rank_arrays(conn: psycopg.Connection, plain: str, clauses: list[Clause], synonym_weight: float):
    """Raíces y su palabra, alternativa, cláusula y peso para ``es_rank_groups``.

    Las palabras sueltas (y las de frases sin sinónimos) son cada una su propia cláusula con
    peso 1, como en ``es_rank``. Cada término con sinónimos es una cláusula con tantas
    alternativas como formas, y pesa tantas palabras con contenido como lo escrito.
    """
    texts = [plain] + [a.text for c in clauses for a in c.alternatives]
    rows = conn.execute(
        "SELECT q.lexemes, q.word_of FROM unnest(%s::text[]) WITH ORDINALITY AS u(t, i) "
        "CROSS JOIN LATERAL es_query_words(regexp_split_to_array(u.t, '\\s+')) AS q ORDER BY u.i",
        (texts,),
    ).fetchall()
    lexemes, slots, alts, clause_ids, weights, factors = [], [], [], [], [], []
    base_lexemes, base_slots = rows[0]
    lexemes += base_lexemes
    slots += base_slots
    alts += base_slots
    clause_ids += base_slots
    weights += [1.0] * len(base_slots)
    factors += [1.0] * len(base_slots)
    next_id = max(base_slots, default=0) + 1
    k = 1
    for clause in clauses:
        clause_id = next_id
        next_id += 1
        weight = float(len(set(rows[k][1])))  # palabras con contenido de lo escrito
        for n_alt, _ in enumerate(clause.alternatives):
            alt_lexemes, alt_slots = rows[k]
            k += 1
            alt_id = next_id
            next_id += 1
            slot_ids = {s: next_id + n for n, s in enumerate(sorted(set(alt_slots)))}
            next_id += len(slot_ids)
            lexemes += alt_lexemes
            slots += [slot_ids[s] for s in alt_slots]
            alts += [alt_id] * len(alt_slots)
            clause_ids += [clause_id] * len(alt_slots)
            weights += [weight] * len(alt_slots)
            factors += [1.0 if n_alt == 0 else synonym_weight] * len(alt_slots)  # la 0 es lo escrito
    return lexemes, slots, alts, clause_ids, weights, factors


def compile_query(
    conn: psycopg.Connection,
    parsed: ParsedQuery,
    *,
    synonyms: bool = True,
    synonym_weight: float = SYNONYM_WEIGHT,
) -> CompiledQuery:
    """Compila la consulta. Con ``synonyms`` (por defecto) añade los sinónimos de la lista,
    que en el orden pesan ``synonym_weight`` (entre 0 y 1) frente a lo escrito."""
    if not 0 < synonym_weight <= 1:
        raise ValueError("synonym_weight debe estar entre 0 (excluido) y 1.")
    if parsed.is_empty:
        raise QueryError("Escribe al menos una palabra para buscar (las exclusiones solas no bastan).")
    warnings = list(parsed.warnings)

    positive = " ".join([parsed.words, *parsed.phrases]).strip()
    words, plain_phrases = list(parsed.words.split()), list(parsed.phrases)
    clauses: list[Clause] = []
    expansions: list[Expansion] = []
    if synonyms:
        split = find_synonyms(conn, parsed.words, parsed.phrases)
        clauses, expansions, unexpanded = _clauses(conn, split.expansions)
        words, plain_phrases = list(split.words) + unexpanded, list(split.phrases)
    plain = " ".join([*words, *plain_phrases]).strip()

    tsquery_sql = sql.SQL(" && ").join(
        [sql.SQL("es_tsquery({})").format(sql.Literal(plain))]
        + [
            sql.SQL("({})").format(
                sql.SQL(" || ").join(sql.SQL("{}::tsquery").format(sql.Literal(a.tsquery)) for a in c.alternatives)
            )
            for c in clauses
        ]
    )
    (tsquery,) = conn.execute(sql.SQL("SELECT ({})::text").format(tsquery_sql)).fetchone()
    lexemes, word_of, alt_of, clause_of, weight_of, factor_of = _rank_arrays(conn, plain, clauses, synonym_weight)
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
    for text in plain_phrases:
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
        clauses=tuple(clauses),
        expansions=tuple(expansions),
        rank_alt_of=tuple(alt_of),
        rank_clause_of=tuple(clause_of),
        rank_weight_of=tuple(weight_of),
        rank_factor_of=tuple(factor_of),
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
    for clause in query.clauses:
        if any(a.phrase for a in clause.alternatives):
            parts.append(sql.SQL("({})").format(sql.SQL(" OR ").join(
                sql.SQL("{} > 0").format(_phrase_count(a.phrase, column)) if a.phrase
                else sql.SQL("es_tsvector({}) @@ {}::tsquery").format(column, sql.Literal(a.tsquery))
                for a in clause.alternatives
            )))  # fmt: skip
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
