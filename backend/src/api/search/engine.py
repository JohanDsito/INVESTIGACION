"""Búsqueda dentro de la biblioteca: por palabras y aproximada (tareas 3 y 4 del Paso 3, CLAUDE.md §14).

1. La consulta se interpreta (:mod:`.query`) y se compila (:mod:`.compile`).
2. PostgreSQL filtra con el índice y ordena con ``es_rank_groups`` (``es_rank`` con los
   sinónimos como alternativas de una misma cláusula). A igual puntuación va primero
   el fragmento con más palabras escritas tal cual (sin mayúsculas ni tildes): "educativa"
   antes que "educación". Es solo un desempate: las coincidencias por familia no se excluyen
   ni se penalizan.
3. Para los resultados que se muestran: resaltado de las palabras buscadas (con sus dos
   formas), páginas en las que cae la coincidencia (con su confianza) y descarte de los
   fragmentos repetidos por el solapamiento.
4. Si quedan puestos libres, la búsqueda aproximada por trigramas (``word_similarity`` con el
   índice ``chunks_text_trgm_idx``) añade los fragmentos que no coinciden por palabras pero se
   parecen al texto buscado: sobre todo pasajes con errores de OCR. Van **siempre después** de
   todas las coincidencias por palabras, ordenados por parecido y marcados "aproximada"
   (decisión del 23 dic. 2026: sin fusión RRF, que sacaba del top 20 las coincidencias por
   familia). Se les aplican las exclusiones y el filtro por documento; se resaltan las
   palabras parecidas a las buscadas.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

import psycopg
from psycopg import sql

from .compile import SYNONYM_WEIGHT, CompiledQuery, compile_query, exclusion_condition, match_condition
from .pages import (
    PageRef,
    is_overlap_duplicate,
    pages_for_offsets,
    pages_label,
    segment_regions,
    word_spans,
)
from .query import parse_query

DEFAULT_LIMIT = 20
WINDOW_FACTOR = 3  # candidatos de más, para reponer los repetidos que se descartan
DEFAULT_THRESHOLD = 0.6  # parecido mínimo (word_similarity) de la búsqueda aproximada
WORD_SIMILARITY = 0.5  # parecido mínimo de una palabra para resaltarla en una aproximada
EXACT = "coincidencia exacta"
APPROXIMATE = "aproximada"


@dataclass(frozen=True)
class Hit:
    doc_id: str
    source_file: str
    title: str | None
    chunk_index: int
    text: str
    score: float | None  # relevancia (es_rank_groups); None en las aproximadas
    exact_words: int  # palabras de la consulta presentes tal como se escribieron
    pages: tuple[PageRef, ...]  # todas las páginas del fragmento
    match_pages: tuple[PageRef, ...]  # páginas en las que cae la coincidencia
    highlights: tuple[tuple[int, int], ...]  # tramos (inicio, fin) del texto a resaltar
    source: str = EXACT  # "coincidencia exacta" o "aproximada"
    similarity: float | None = None  # parecido 0–1 (word_similarity); solo en las aproximadas

    @property
    def ref(self) -> str:
        return f"{self.doc_id}-{self.chunk_index:05d}"

    @property
    def page_label(self) -> str:
        return pages_label(self.match_pages or self.pages)


@dataclass(frozen=True)
class SearchResult:
    query: CompiledQuery
    hits: tuple[Hit, ...]
    total: int  # fragmentos que coinciden por palabras (antes de descartar repetidos)
    # Fragmentos que solo salen por la búsqueda aproximada. None = no se calculó: estaba
    # desactivada o las coincidencias por palabras ya llenaban los puestos (contarlas
    # duplicaba el tiempo con palabras comunes: "sociólogo", de 217 a 488 ms).
    approximate_total: int | None = None

    @property
    def warnings(self) -> tuple[str, ...]:
        return self.query.warnings

    @property
    def notes(self) -> tuple[str, ...]:
        """Sinónimos añadidos ("«calidad»: también se buscó «eficiencia interna»…")."""
        return self.query.notes


@dataclass
class _Row:
    chunk_id: int
    doc_id: str
    source_file: str
    title: str | None
    chunk_index: int
    text: str
    overlap_prev: int
    score: float | None
    exact: int
    highlights: list[tuple[int, int]]
    similarity: float | None = None


def _ranked_rows(conn, query: CompiledQuery, doc_ids, window: int) -> tuple[list[_Row], int]:
    where = [match_condition(query, sql.Identifier("c", "text"))]
    params: dict = {"lex": list(query.rank_lexemes), "wo": list(query.rank_word_of),
                    "alt": list(query.rank_alt_of), "cl": list(query.rank_clause_of),
                    "wt": list(query.rank_weight_of), "fx": list(query.rank_factor_of),
                    "exact": list(query.exact_words), "window": window}  # fmt: skip
    if doc_ids:
        where.append(sql.SQL("d.doc_id = ANY(%(docs)s)"))
        params["docs"] = list(doc_ids)
    stmt = sql.SQL(
        """
        WITH cand AS (
            SELECT c.id, c.chunk_index, c.text, c.overlap_prev,
                   d.doc_id, d.source_file, d.title,
                   es_rank_groups(c.text, %(lex)s::text[], %(wo)s::integer[], %(alt)s::integer[],
                                  %(cl)s::integer[], %(wt)s::double precision[],
                                  %(fx)s::double precision[]) AS score
            FROM chunks c
            JOIN documents d ON d.id = c.document_id
            WHERE {where}
        )
        SELECT id, doc_id, source_file, title, chunk_index, text, overlap_prev, score,
               (SELECT count(*) FROM unnest(%(exact)s::text[]) AS w
                WHERE f_unaccent(lower(cand.text)) ~ ('\\m' || w || '\\M'))::integer AS exact,
               count(*) OVER () AS total
        FROM cand
        ORDER BY round(score::numeric, 9) DESC, exact DESC, doc_id, chunk_index
        LIMIT %(window)s
        """
    ).format(where=sql.SQL(" AND ").join(where))
    rows = conn.execute(stmt, params).fetchall()
    total = rows[0][-1] if rows else 0
    return [_Row(*row[:9], highlights=[]) for row in rows], total


def _approximate_rows(
    conn, query: CompiledQuery, doc_ids, window: int, threshold: float
) -> tuple[list[_Row], int]:
    """Fragmentos que se parecen al texto buscado y no coinciden por palabras."""
    text = sql.Identifier("c", "text")
    where = [
        sql.SQL("f_unaccent(lower(%(q)s)) OPERATOR(extensions.<%%) f_unaccent(lower(c.text))"),
        sql.SQL("NOT {}").format(match_condition(query, text)),
        exclusion_condition(query, text),
    ]
    params: dict = {"q": query.positive_text, "window": window}
    if doc_ids:
        where.append(sql.SQL("d.doc_id = ANY(%(docs)s)"))
        params["docs"] = list(doc_ids)
    stmt = sql.SQL(
        """
        SELECT c.id, d.doc_id, d.source_file, d.title, c.chunk_index, c.text, c.overlap_prev,
               extensions.word_similarity(f_unaccent(lower(%(q)s)), f_unaccent(lower(c.text))) AS sim,
               count(*) OVER () AS total
        FROM chunks c
        JOIN documents d ON d.id = c.document_id
        WHERE {where}
        ORDER BY sim DESC, d.doc_id, c.chunk_index
        LIMIT %(window)s
        """
    ).format(where=sql.SQL(" AND ").join(where))
    # El operador <% usa este umbral; se fija solo para esta consulta y se restituye después.
    with conn.transaction():
        conn.execute("SELECT extensions.word_similarity('', '')")  # carga pg_trgm y su parámetro
        (previous,) = conn.execute("SELECT current_setting('pg_trgm.word_similarity_threshold')").fetchone()
        conn.execute("SELECT set_config('pg_trgm.word_similarity_threshold', %s, true)", (str(threshold),))
        rows = conn.execute(stmt, params).fetchall()
        conn.execute("SELECT set_config('pg_trgm.word_similarity_threshold', %s, true)", (previous,))
    total = rows[0][-1] if rows else 0
    return [_Row(*row[:7], score=None, exact=0, highlights=[], similarity=row[7]) for row in rows], total


def _highlight(conn, query: CompiledQuery, rows: list[_Row], *, similar: bool = False) -> None:
    """Marca las palabras cuyas raíces (forma A o B) son raíces de la consulta.

    Con ``similar`` (resultados aproximados) marca también las palabras que se parecen a una
    palabra buscada (trigramas, sin mayúsculas ni tildes), entera o en parte: "cultral" por
    "cultural"; "campocientífico" (palabras pegadas por el OCR) o "subcampo" por "campo".
    """
    spans_by_row = [word_spans(r.text) for r in rows]
    words = sorted({r.text[a:b] for r, spans in zip(rows, spans_by_row) for a, b in spans})
    if not words or not query.rank_lexemes:
        return
    matching = {
        w
        for (w,) in conn.execute(
            """
            SELECT w FROM unnest(%(words)s::text[]) AS w
            WHERE EXISTS (SELECT 1 FROM unnest(to_tsvector('public.spanish_unaccent'::regconfig, w)) t
                          WHERE t.lexeme = ANY(%(lex)s::text[]))
               OR EXISTS (SELECT 1 FROM unnest(to_tsvector('pg_catalog.spanish'::regconfig, w)) t
                          WHERE t.lexeme = ANY(%(lex)s::text[]))
               OR EXISTS (SELECT 1 FROM unnest(%(qwords)s::text[]) AS q
                          WHERE greatest(extensions.similarity(f_unaccent(lower(w)), q),
                                         extensions.word_similarity(q, f_unaccent(lower(w)))) >= %(sim)s)
            """,
            {"words": words, "lex": list(query.rank_lexemes),
             "qwords": list(query.exact_words) if similar else [], "sim": WORD_SIMILARITY},  # fmt: skip
        )
    }
    for r, spans in zip(rows, spans_by_row):
        r.highlights = [(a, b) for a, b in spans if r.text[a:b] in matching]


def _drop_overlap_duplicates(rows: list[_Row]) -> list[_Row]:
    kept: list[_Row] = []
    by_key: dict[tuple[str, int], _Row] = {}
    for r in rows:
        prev = by_key.get((r.doc_id, r.chunk_index - 1))
        nxt = by_key.get((r.doc_id, r.chunk_index + 1))
        if prev and is_overlap_duplicate(prev.text, prev.highlights, r.text, r.highlights, r.overlap_prev):
            continue
        if nxt and is_overlap_duplicate(r.text, r.highlights, nxt.text, nxt.highlights, nxt.overlap_prev):
            continue
        kept.append(r)
        by_key[(r.doc_id, r.chunk_index)] = r
    return kept


def _pages(conn, rows: list[_Row]) -> dict[int, list[tuple[PageRef, str]]]:
    """Por fragmento: sus páginas en orden, cada una con el texto de su tramo."""
    out: dict[int, list[tuple[PageRef, str]]] = {r.chunk_id: [] for r in rows}
    if not rows:
        return out
    for chunk_id, pdf_page, segment, printed, conf, review, raw in conn.execute(
        """
        SELECT c.id, p.pdf_page,
               substr(p.clean_text, (s.span->>'char_start')::integer + 1,
                      (s.span->>'char_end')::integer - (s.span->>'char_start')::integer),
               p.printed_page, p.printed_confidence, p.printed_needs_review, p.printed_raw
        FROM chunks c
        CROSS JOIN LATERAL jsonb_array_elements(c.page_spans) WITH ORDINALITY AS s(span, ord)
        JOIN pages p ON p.document_id = c.document_id AND p.pdf_page = (s.span->>'pdf_page')::integer
        WHERE c.id = ANY(%s)
        ORDER BY c.id, s.ord
        """,
        ([r.chunk_id for r in rows],),
    ):
        out[chunk_id].append((PageRef(pdf_page, printed, conf, review, raw), segment))
    return out


def _hit(row: _Row, pages: list[tuple[PageRef, str]], source: str) -> Hit:
    refs = [p for p, _ in pages]
    try:
        regions = segment_regions(row.text, [seg for _, seg in pages])
        match = pages_for_offsets(regions, refs, row.highlights)
    except ValueError:
        match = []  # sin correspondencia segura: se muestran todas las páginas del fragmento
    return Hit(
        doc_id=row.doc_id,
        source_file=row.source_file,
        title=row.title,
        chunk_index=row.chunk_index,
        text=row.text,
        score=row.score,
        exact_words=row.exact,
        pages=tuple(refs),
        match_pages=tuple(match),
        highlights=tuple(row.highlights),
        source=source,
        similarity=row.similarity,
    )


def search(
    conn: psycopg.Connection,
    text: str,
    *,
    doc_ids: Sequence[str] | None = None,
    limit: int = DEFAULT_LIMIT,
    approximate: bool = True,
    threshold: float = DEFAULT_THRESHOLD,
    synonyms: bool = True,
    synonym_weight: float = SYNONYM_WEIGHT,
) -> SearchResult:
    """Busca ``text`` (sintaxis de :mod:`.query`) y devuelve los mejores ``limit`` fragmentos.

    Primero las coincidencias por palabras; si sobran puestos y ``approximate`` está activo,
    las aproximadas con parecido ``>= threshold`` (0–1). Si las coincidencias por palabras
    llenan los ``limit`` puestos, la búsqueda aproximada no se hace. Con ``synonyms`` (por
    defecto) se buscan también los sinónimos de la lista, con peso ``synonym_weight`` frente
    a lo escrito (0,7); ``result.notes`` dice cuáles se añadieron.
    """
    query = compile_query(conn, parse_query(text), synonyms=synonyms, synonym_weight=synonym_weight)
    rows, total = _ranked_rows(conn, query, doc_ids, window=_window(limit))
    _highlight(conn, query, rows)
    rows = _drop_overlap_duplicates(rows)[:limit]
    tagged = [(r, EXACT) for r in rows]

    approximate_total = None
    free = limit - len(rows)
    if approximate and free > 0:
        approx, approximate_total = _approximate_rows(conn, query, doc_ids, _window(free), threshold)
        _highlight(conn, query, approx, similar=True)
        tagged += [(r, APPROXIMATE) for r in _drop_overlap_duplicates(approx)[:free]]

    pages = _pages(conn, [r for r, _ in tagged])
    hits = tuple(_hit(r, pages[r.chunk_id], source) for r, source in tagged)
    return SearchResult(query=query, hits=hits, total=total, approximate_total=approximate_total)


def _window(limit: int) -> int:
    return max(limit * WINDOW_FACTOR, limit + 10)
