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

Límites (Paso API, tarea 4; decisiones del 23 dic. 2026, CLAUDE.md §15). Ordenar obliga a
analizar de nuevo el texto de cada candidato: con palabras muy comunes, a 15.000 páginas, pasaba
de 5 s (10 s con sinónimos) en Supabase.

- **Palabras muy comunes:** antes de ordenar se cuentan las coincidencias solo con el índice
  (el ``tsquery``, que incluye los sinónimos). Si pasan de ``rank_limit``, los resultados se
  muestran **sin ordenar por relevancia**, en el orden de la biblioteca (documento y página), con
  un aviso que sugiere añadir una palabra o elegir un documento. Sin frases el recuento es exacto;
  con frases (también un sinónimo de varias palabras) es un máximo, y el aviso dice "hasta".
- **Búsqueda aproximada:** se corta a los ``approximate_timeout_ms`` y lo avisa. Se puede lanzar
  a propósito sin el corte (``approximate_full``), solo eligiendo documentos; sigue valiendo el
  límite general de cada consulta de la API (30 s).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

import psycopg
from psycopg import sql

from .compile import (
    SYNONYM_WEIGHT,
    CompiledQuery,
    QueryError,
    compile_query,
    exclusion_condition,
    match_condition,
)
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
# Coincidencias (contando los sinónimos) por encima de las cuales no se ordena por relevancia.
# Medido en Supabase con 15.000 páginas (docs/api.md): la búsqueda completa cuesta en la base
# ~0,8 ms por candidato ("caballero"), ~1,45 ms con sinónimos y hasta ~1,8 ms ("señora"); con
# 1.000 candidatos queda en unos 2 s en el peor caso medido.
# Paso 4, tarea 7: con cinco documentos del tema (1.055 páginas) el umbral se mantiene; se vuelve
# a evaluar con documentos reales del cliente (CLAUDE.md §16).
RANK_LIMIT = 1000
APPROXIMATE_TIMEOUT_MS = 2000  # corte de la búsqueda aproximada
UNRANKED = "sin ordenar por relevancia"
UNRANKED_ORDER = "alternando documentos"  # cómo se muestran los resultados sin ordenar
# Estado de la búsqueda aproximada.
APPROX_OFF = "off"  # desactivada
APPROX_NOT_NEEDED = "not_needed"  # las coincidencias por palabras llenaban los puestos
APPROX_DONE = "done"
APPROX_CUT = "cut"  # se cortó por tiempo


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
    # score es None en las aproximadas y cuando el resultado no se ordenó (``SearchResult.ranked``)
    similarity: float | None = None  # parecido 0–1 (word_similarity); solo en las aproximadas

    @property
    def ref(self) -> str:
        return f"{self.doc_id}-{self.chunk_index:05d}"

    @property
    def page_label(self) -> str:
        return pages_label(self.match_pages or self.pages)


@dataclass(frozen=True)
class DocCount:
    """Coincidencias de un documento (con el índice; un máximo si la consulta tiene frases)."""

    doc_id: str
    title: str | None
    source_file: str
    count: int


@dataclass(frozen=True)
class SearchResult:
    query: CompiledQuery
    hits: tuple[Hit, ...]
    total: int  # fragmentos que coinciden por palabras (antes de descartar repetidos)
    # Fragmentos que solo salen por la búsqueda aproximada. None = no se calculó: estaba
    # desactivada o las coincidencias por palabras ya llenaban los puestos (contarlas
    # duplicaba el tiempo con palabras comunes: "sociólogo", de 217 a 488 ms).
    approximate_total: int | None = None
    # False: demasiadas coincidencias para ordenarlas (``rank_limit``); se muestran en el orden
    # de la biblioteca y ``total`` sale del índice (un máximo si ``total_is_upper_bound``).
    ranked: bool = True
    total_is_upper_bound: bool = False
    approximate_status: str = APPROX_OFF
    notices: tuple[str, ...] = ()  # avisos del motor: resultados sin ordenar, aproximada cortada
    # Solo sin ordenar: coincidencias por documento, de más a menos, para elegir uno.
    doc_counts: tuple[DocCount, ...] = ()

    @property
    def warnings(self) -> tuple[str, ...]:
        return self.query.warnings + self.notices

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
        ORDER BY round(score::numeric, 9) DESC, exact DESC, length(doc_id), doc_id, chunk_index
        LIMIT %(window)s
        """
    ).format(where=sql.SQL(" AND ").join(where))
    rows = conn.execute(stmt, params).fetchall()
    total = rows[0][-1] if rows else 0
    return [_Row(*row[:9], highlights=[]) for row in rows], total


def _index_counts(conn, query: CompiledQuery, doc_ids) -> list[DocCount]:
    """Fragmentos que cumplen el ``tsquery`` (con sinónimos) en cada documento, de más a menos,
    solo con el índice: sin analizar de nuevo el texto. Exactos si la consulta no tiene frases;
    si las tiene, máximos."""
    where = [sql.SQL("es_tsvector(c.text) @@ {}::tsquery").format(sql.Literal(query.tsquery))]
    params: dict = {}
    if doc_ids:
        where.append(sql.SQL("d.doc_id = ANY(%(docs)s)"))
        params["docs"] = list(doc_ids)
    stmt = sql.SQL(
        "SELECT d.doc_id, d.title, d.source_file, count(*) AS n "
        "FROM chunks c JOIN documents d ON d.id = c.document_id WHERE {} "
        "GROUP BY d.id, d.doc_id, d.title, d.source_file "
        "ORDER BY n DESC, length(d.doc_id), d.doc_id"
    ).format(sql.SQL(" AND ").join(where))
    return [DocCount(*row) for row in conn.execute(stmt, params).fetchall()]


def _has_phrases(query: CompiledQuery) -> bool:
    return bool(
        query.phrases
        or query.excluded_phrases
        or any(a.phrase for clause in query.clauses for a in clause.alternatives)
    )


UNRANKED_BATCH = 500  # candidatos por tanda al comprobar frases y exclusiones (vía sin ordenar)


def _unranked_rows(conn, query: CompiledQuery, doc_ids, window: int) -> list[_Row]:
    """Los primeros fragmentos que cumplen la consulta, sin ordenar por relevancia (sin
    ``es_rank_groups``), **alternando documentos**: el primer candidato de cada documento, luego
    el segundo… (Paso 4, tarea 7: en el orden de la biblioteca, los 20 primeros de «educación»
    salían todos del primer documento, el que menos trataba de educación).

    El orden es total y no depende de ``window``: los primeros 20 son los mismos al pedir 20 que
    al pedir 40 (la interfaz agrega los nuevos debajo; CLAUDE.md §16, tarea 4). En dos pasos:

    1. Con el índice, todos los candidatos del ``tsquery`` (que incluye a los que cumplen la
       consulta), ya ordenados, sin analizar ningún texto. El puesto de un candidato en su
       documento sale de esos candidatos; las frases que se descartan después no mueven a los
       demás.
    2. Las frases y las exclusiones de frases (que obligan a analizar el texto) se comprueban
       por tandas, en ese orden, hasta llenar ``window``. Ordenar después de comprobar las
       frases en todos los candidatos costaba ~5 veces más ("campo" con sinónimos, 10.403
       candidatos a 15.000 páginas: 934 ms frente a 193 ms con 20 resultados).
    """
    where = [sql.SQL("es_tsvector(c.text) @@ {}::tsquery").format(sql.Literal(query.tsquery))]
    params: dict = {}
    if doc_ids:
        where.append(sql.SQL("d.doc_id = ANY(%(docs)s)"))
        params["docs"] = list(doc_ids)
    columns = sql.SQL("c.id, d.doc_id, d.source_file, d.title, c.chunk_index, c.text, c.overlap_prev")
    base = sql.SQL("FROM chunks c JOIN documents d ON d.id = c.document_id")
    # Solo identificadores y posiciones: el texto de los candidatos no se lee hasta el paso 2.
    ids_stmt = sql.SQL(
        "SELECT id FROM ("
        " SELECT c.id, d.doc_id,"
        " row_number() OVER (PARTITION BY c.document_id ORDER BY c.chunk_index) AS turn"
        " {} WHERE {}"
        ") t ORDER BY turn, length(doc_id), doc_id"
    ).format(base, sql.SQL(" AND ").join(where))
    if not _has_phrases(query):  # el tsquery es toda la condición
        limited = sql.SQL("{} LIMIT %(window)s").format(ids_stmt)
        ids = [row[0] for row in conn.execute(limited, {**params, "window": window}).fetchall()]
        stmt = sql.SQL("SELECT {} {} WHERE c.id = ANY(%(ids)s)").format(columns, base)
        position = {chunk_id: n for n, chunk_id in enumerate(ids)}
        rows = sorted(conn.execute(stmt, {"ids": ids}).fetchall(), key=lambda row: position[row[0]])
        return [_Row(*row, score=None, exact=0, highlights=[]) for row in rows]

    ids = [row[0] for row in conn.execute(ids_stmt, params).fetchall()]
    check = sql.SQL("SELECT {} {} WHERE c.id = ANY(%(ids)s) AND {}").format(
        columns, base, match_condition(query, sql.Identifier("c", "text"))
    )
    found: list[tuple] = []
    batch = max(window, UNRANKED_BATCH)
    for i in range(0, len(ids), batch):
        part = ids[i : i + batch]
        position = {chunk_id: n for n, chunk_id in enumerate(part)}
        rows = conn.execute(check, {"ids": part}).fetchall()
        found.extend(sorted(rows, key=lambda row: position[row[0]]))
        if len(found) >= window:
            break
    return [_Row(*row, score=None, exact=0, highlights=[]) for row in found[:window]]


def _thousands(n: int) -> str:
    return f"{n:,}".replace(",", ".")


DOC_COUNTS_HINT = "o elige un documento (abajo, cuántos hay en cada uno)."


def rank_notice(text: str, count: int, *, synonyms_added: bool, upper_bound: bool, has_phrase: bool) -> str:
    """Aviso de resultados sin ordenar, con la forma de afinar que sirve para esa consulta.

    Paso 4, tarea 7: el ejemplo fijo de antes («… Banco Mundial») no ayudaba. Ahora, con varias
    palabras, se sugieren esas mismas palabras como frase exacta, entre comillas latinas (que
    llegan intactas también desde PowerShell); con una sola, añadir palabras o escribir una frase;
    con una frase, alargarla. Siempre, elegir un documento.
    """
    text = " ".join(text.split())
    subject = f'"{text}"' + (" (con sus sinónimos)" if synonyms_added else "")
    amount = ("hasta " if upper_bound else "") + _thousands(count)
    if has_phrase:
        tip = f"Para afinar, alarga la frase {DOC_COUNTS_HINT}"
    elif len(text.split()) > 1:
        tip = f"Para afinar, búscalas como frase exacta, entre comillas: «{text}», {DOC_COUNTS_HINT}"
    else:
        tip = f"Para afinar, añade otra palabra o escribe una frase exacta entre comillas, {DOC_COUNTS_HINT}"
    return (
        f"{subject} aparece en {amount} fragmentos: demasiados para ordenarlos por relevancia, "
        f"así que se muestran {UNRANKED}, {UNRANKED_ORDER}. {tip}"
    )


def cut_notice(seconds: float, *, with_docs: bool) -> str:
    where = "en los documentos elegidos" if with_docs else "eligiendo uno o más documentos"
    amount = f"{seconds:g}".replace(".", ",")
    return (
        f"La búsqueda aproximada (para errores de OCR) tardaba más de {amount} s y se cortó: no "
        f"se muestran resultados aproximados. Puedes lanzarla a propósito, sin límite de tiempo, {where}."
    )


def _approximate_statement(query: CompiledQuery, doc_ids) -> sql.Composable:
    text = sql.Identifier("c", "text")
    where = [
        sql.SQL("f_unaccent(lower(%(q)s)) OPERATOR(extensions.<%%) f_unaccent(lower(c.text))"),
        sql.SQL("NOT {}").format(match_condition(query, text)),
        exclusion_condition(query, text),
    ]
    if doc_ids:
        where.append(sql.SQL("d.doc_id = ANY(%(docs)s)"))
    return sql.SQL(
        """
        SELECT c.id, d.doc_id, d.source_file, d.title, c.chunk_index, c.text, c.overlap_prev,
               extensions.word_similarity(f_unaccent(lower(%(q)s)), f_unaccent(lower(c.text))) AS sim,
               count(*) OVER () AS total
        FROM chunks c
        JOIN documents d ON d.id = c.document_id
        WHERE {where}
        ORDER BY sim DESC, length(d.doc_id), d.doc_id, c.chunk_index
        LIMIT %(window)s
        """
    ).format(where=sql.SQL(" AND ").join(where))


def _approximate_rows(
    conn, query: CompiledQuery, doc_ids, window: int, threshold: float, timeout_ms: int | None
) -> tuple[list[_Row], int] | None:
    """Fragmentos que se parecen al texto buscado y no coinciden por palabras.

    ``None`` si la consulta pasa de ``timeout_ms`` (sin corte si es ``None``).
    """
    params: dict = {"q": query.positive_text, "window": window}
    if doc_ids:
        params["docs"] = list(doc_ids)
    stmt = _approximate_statement(query, doc_ids)
    # El operador <% usa este umbral, y el corte es un statement_timeout: los dos se fijan solo
    # para esta consulta, dentro de un punto de guardado, y se restituyen después (si la consulta
    # se cancela, deshacer el punto de guardado también los restituye).
    try:
        with conn.transaction():
            conn.execute("SELECT extensions.word_similarity('', '')")  # carga pg_trgm y su parámetro
            (previous, previous_timeout) = conn.execute(
                "SELECT current_setting('pg_trgm.word_similarity_threshold'), current_setting('statement_timeout')"
            ).fetchone()
            conn.execute("SELECT set_config('pg_trgm.word_similarity_threshold', %s, true)", (str(threshold),))
            if timeout_ms:
                conn.execute("SELECT set_config('statement_timeout', %s, true)", (str(int(timeout_ms)),))
            rows = conn.execute(stmt, params).fetchall()
            conn.execute("SELECT set_config('statement_timeout', %s, true)", (previous_timeout,))
            conn.execute("SELECT set_config('pg_trgm.word_similarity_threshold', %s, true)", (previous,))
    except psycopg.errors.QueryCanceled:
        if not timeout_ms:
            raise  # el límite general de la consulta, no el corte de la aproximada
        return None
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
    for chunk_id, pdf_page, segment, printed, conf, review, raw, ocr_review in conn.execute(
        """
        SELECT c.id, p.pdf_page,
               substr(p.clean_text, (s.span->>'char_start')::integer + 1,
                      (s.span->>'char_end')::integer - (s.span->>'char_start')::integer),
               p.printed_page, p.printed_confidence, p.printed_needs_review, p.printed_raw,
               p.ocr_needs_review
        FROM chunks c
        CROSS JOIN LATERAL jsonb_array_elements(c.page_spans) WITH ORDINALITY AS s(span, ord)
        JOIN pages p ON p.document_id = c.document_id AND p.pdf_page = (s.span->>'pdf_page')::integer
        WHERE c.id = ANY(%s)
        ORDER BY c.id, s.ord
        """,
        ([r.chunk_id for r in rows],),
    ):
        out[chunk_id].append((PageRef(pdf_page, printed, conf, review, raw, ocr_review), segment))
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
    rank_limit: int | None = RANK_LIMIT,
    approximate_timeout_ms: int | None = APPROXIMATE_TIMEOUT_MS,
    approximate_full: bool = False,
) -> SearchResult:
    """Busca ``text`` (sintaxis de :mod:`.query`) y devuelve los mejores ``limit`` fragmentos.

    Primero las coincidencias por palabras; si sobran puestos y ``approximate`` está activo,
    las aproximadas con parecido ``>= threshold`` (0–1). Si las coincidencias por palabras
    llenan los ``limit`` puestos, la búsqueda aproximada no se hace. Con ``synonyms`` (por
    defecto) se buscan también los sinónimos de la lista, con peso ``synonym_weight`` frente
    a lo escrito (0,7); ``result.notes`` dice cuáles se añadieron.

    Si las coincidencias (contadas con el índice, sinónimos incluidos) pasan de ``rank_limit``
    (``None`` o 0: sin límite), no se ordenan: ``result.ranked`` es falso y un aviso lo dice.
    La búsqueda aproximada se corta a los ``approximate_timeout_ms`` (``None`` o 0: sin corte)
    y lo avisa; ``approximate_full`` la hace sin corte y exige ``doc_ids``.
    """
    if approximate_full:
        if not doc_ids:
            raise QueryError(
                "La búsqueda aproximada sin límite de tiempo solo se hace en documentos concretos: "
                "elige uno o más documentos."
            )
        approximate, approximate_timeout_ms = True, None
    query = compile_query(conn, parse_query(text), synonyms=synonyms, synonym_weight=synonym_weight)
    notices: list[str] = []
    ranked, upper_bound = True, False
    counts = _index_counts(conn, query, doc_ids) if rank_limit else []
    count = sum(c.count for c in counts)
    doc_counts: tuple[DocCount, ...] = ()
    if rank_limit and count > rank_limit:
        ranked, upper_bound, total = False, _has_phrases(query), count
        doc_counts = tuple(counts)
        rows = _unranked_rows(conn, query, doc_ids, window=_window(limit))
        notices.append(rank_notice(query.positive_text or text, count, synonyms_added=bool(query.expansions),
                                   upper_bound=upper_bound, has_phrase=bool(query.parsed.phrases)))  # fmt: skip
    else:
        rows, total = _ranked_rows(conn, query, doc_ids, window=_window(limit))
    _highlight(conn, query, rows)
    rows = _drop_overlap_duplicates(rows)[:limit]
    tagged = [(r, EXACT) for r in rows]

    approximate_total = None
    status = APPROX_OFF
    free = limit - len(rows)
    if approximate and free <= 0:
        status = APPROX_NOT_NEEDED
    elif approximate:
        found = _approximate_rows(conn, query, doc_ids, _window(free), threshold, approximate_timeout_ms)
        if found is None:
            status = APPROX_CUT
            notices.append(cut_notice(approximate_timeout_ms / 1000, with_docs=bool(doc_ids)))
        else:
            status = APPROX_DONE
            approx, approximate_total = found
            _highlight(conn, query, approx, similar=True)
            tagged += [(r, APPROXIMATE) for r in _drop_overlap_duplicates(approx)[:free]]

    pages = _pages(conn, [r for r, _ in tagged])
    hits = tuple(_hit(r, pages[r.chunk_id], source) for r, source in tagged)
    return SearchResult(
        query=query, hits=hits, total=total, approximate_total=approximate_total, ranked=ranked,
        total_is_upper_bound=upper_bound, approximate_status=status, notices=tuple(notices),
        doc_counts=doc_counts,
    )


def _window(limit: int) -> int:
    return max(limit * WINDOW_FACTOR, limit + 10)
