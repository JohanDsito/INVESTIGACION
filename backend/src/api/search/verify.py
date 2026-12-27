"""Verificador de citas (tarea 6 del Paso 3, CLAUDE.md §14, decisión 7).

Comprueba si una cita está en la biblioteca y dónde (documento, páginas, pasaje real).

1. La cita se normaliza (:func:`normalize`): sin mayúsculas, tildes ni puntuación, con las
   palabras cortadas a final de línea unidas de nuevo. Las citas largas se parten en trozos
   (:func:`split_pieces`).
2. Candidatos de dos fuentes, las dos con índice:
   - trigramas (``word_similarity`` ≥ 0,8 con ``chunks_text_trgm_idx``): el pasaje casi igual;
   - palabras de la cita (índice de texto completo): los fragmentos que reúnen más palabras,
     pesando más las raras. Encuentra pasajes con OCR dañado aunque los trigramas no basten:
     las palabras que quedaron intactas bastan. Con umbrales de trigramas más bajos el índice
     no filtra (con 0,4 devolvía 1.933 de 1.967 fragmentos) y cada cita tardaba ~0,7 s con
     solo dos libros; con 0,6 y 15.000 páginas, una mediana de 1,6 s y hasta 5,6 s. Con 0,8:
     0,24 s y 0,54 s, y la calibración da los mismos números (tarea 7, 23 dic. 2026).
3. Cada candidato se alinea con ``difflib.SequenceMatcher(autojunk=False)`` sobre el texto
   de sus páginas y las vecinas (:func:`align`), así que una cita que cruza de página tiene
   las dos. Antes, una votación barata (grupos de 4 letras y palabras enteras) propone dónde
   está el pasaje; ``SequenceMatcher`` solo compara esas ventanas. El parecido (0–100 %) es
   el de la cita con el pasaje encontrado.
5. Una cita que aparece varias veces devuelve todas las apariciones de 75 % o más.
4. Veredicto (:func:`verdict_for`): ≥ 95 % "coincide"; 75–95 % "coincide en parte: revisar";
   < 75 % "no encontrada: no verificada" (R2). Umbrales calibrados con citas exactas, con
   daño de OCR simulado y real, y con citas inventadas (``test_verify_books_db.py``).

**Nunca usa sinónimos**: busca la cita tal cual se escribió.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Sequence

import psycopg

from .pages import PageRef, pages_label
from .trigram import word_similarity_threshold

MATCH = "coincide"
PARTIAL = "coincide en parte: revisar"
NOT_FOUND = "no encontrada: no verificada"
MATCH_THRESHOLD = 95.0
PARTIAL_THRESHOLD = 75.0

PIECE_CHARS = 400  # largo máximo (normalizado) de un trozo de cita
CANDIDATE_THRESHOLD = 0.8  # word_similarity mínimo para ser candidato por trigramas (tarea 7)
CANDIDATES_PER_PIECE = 8  # por cada fuente de candidatos
WORD_ANCHORS = 4  # ventanas que proponen las palabras enteras
GRAM = 4  # largo de los grupos de letras que votan dónde está el pasaje
REFINE_FROM = 0.5  # parecido desde el que se ajusta el pasaje letra a letra
ANCHORS = 8  # ventanas que se prueban en align (una por cada bloque común más largo)
NEIGHBOR_PAGES = 1  # páginas vecinas que se añaden a las del fragmento candidato

_HYPHEN_BREAK = re.compile(r"(?<=\w)-[ \t]*\n\s*(?=\w)")


def verdict_for(similarity: float) -> str:
    if similarity >= MATCH_THRESHOLD:
        return MATCH
    if similarity >= PARTIAL_THRESHOLD:
        return PARTIAL
    return NOT_FOUND


def normalize(text: str) -> tuple[str, list[int]]:
    """Texto para comparar y, por cada carácter suyo, su posición en ``text``.

    Minúsculas, sin tildes (NFKD: también ligaduras como "ﬁ"), letras y números separados por
    un solo espacio. Una palabra cortada con guion a final de línea ("educa-\\nción") se une.
    """
    skip: set[int] = set()
    for m in _HYPHEN_BREAK.finditer(text):
        skip.update(range(m.start(), m.end()))
    out: list[str] = []
    positions: list[int] = []
    pending_space = False
    for i, ch in enumerate(text):
        if i in skip:
            continue
        for c in unicodedata.normalize("NFKD", ch):
            if unicodedata.combining(c):
                continue
            c = c.lower()
            if c.isalnum():
                if pending_space and out:
                    out.append(" ")
                    positions.append(i)
                pending_space = False
                out.append(c)
                positions.append(i)
            else:
                pending_space = True
    return "".join(out), positions


def split_pieces(quote: str, max_chars: int = PIECE_CHARS) -> list[str]:
    """Parte una cita larga en trozos parecidos de como mucho ``max_chars`` (normalizados)."""
    words = quote.split()
    total = len(normalize(quote)[0])
    if total <= max_chars:
        return [" ".join(words)]
    sizes = [len(normalize(w)[0]) + 1 for w in words]
    n = -(-total // max_chars)  # techo
    while True:
        target = sum(sizes) / n
        pieces: list[list[str]] = [[] for _ in range(n)]
        cumulative = 0.0
        for w, size in zip(words, sizes):
            # Cada palabra va al trozo en el que cae su mitad: trozos de largo parecido.
            pieces[min(n - 1, int((cumulative + size / 2) / target))].append(w)
            cumulative += size
        pieces = [p for p in pieces if p]
        if all(len(normalize(" ".join(p))[0]) <= max_chars for p in pieces):
            return [" ".join(p) for p in pieces]
        n += 1


def align(short: str, long: str) -> tuple[float, int, int]:
    """Mejor pasaje de ``long`` para ``short`` (ambos normalizados): (parecido 0–1, inicio, fin).

    Primero se localiza el pasaje por **palabras** (:func:`_anchor_starts`), que proponen
    hasta ``ANCHORS`` ventanas del largo de ``short``; comparar letra a letra contra páginas
    enteras era lento (~0,2 s por ventana). La mejor ventana se ajusta después, letra a letra,
    a las inserciones y omisiones (el OCR cambia el largo) y a los límites de palabra.
    """
    if not short or not long:
        return 0.0, 0, 0
    m = len(short)
    best = (0.0, 0, min(m, len(long)))
    tried: list[int] = []
    near = max(10, m // 5)
    for start in _anchor_starts(short, long):
        start = max(0, min(start, len(long) - m))
        if any(abs(start - t) < near for t in tried):
            continue  # casi la misma ventana: el ajuste de después cubre la diferencia
        tried.append(start)
        ratio = _ratio(short, long[start : start + m], best[0])
        if ratio > best[0]:
            best = (ratio, start, start + m)
    ratio, start, end = best
    if ratio < REFINE_FROM:
        return ratio, start, end  # no se parece: no merece el ajuste fino
    # Ajuste: región que de verdad cubren los bloques comunes, con un margen alrededor.
    margin = max(10, m // 4)
    lo, hi = max(0, start - margin), min(len(long), end + margin)
    blocks = [blk for blk in SequenceMatcher(None, short, long[lo:hi], autojunk=False).get_matching_blocks() if blk.size]
    candidates = [(start, end)]
    if blocks:
        candidates.append((lo + blocks[0].b - blocks[0].a, lo + blocks[-1].b + blocks[-1].size + (m - blocks[-1].a - blocks[-1].size)))
        candidates.append((lo + blocks[0].b, lo + blocks[-1].b + blocks[-1].size))
    for s, e in candidates:
        s, e = _word_bounds(long, max(0, s), min(len(long), e))
        r = _ratio(short, long[s:e], 0.0)
        if r > ratio or (r == ratio and (s, e) != (start, end) and e - s < end - start):
            ratio, start, end = r, s, e
    return ratio, start, end


def _ratio(short: str, window: str, floor: float) -> float:
    """Parecido de ``short`` con ``window``; 0 si su cota superior rápida no pasa de ``floor``."""
    sm = SequenceMatcher(None, window, short, autojunk=False)
    if sm.real_quick_ratio() <= floor or sm.quick_ratio() <= floor:
        return 0.0
    return sm.ratio()


def _anchor_starts(short: str, long: str) -> list[int]:
    """Inicios de ventana: los de los grupos de 4 letras y los de las palabras enteras.

    Cada votación acierta en casos distintos (medido con OCR simulado al 10–15 %); se prueban
    las dos y ``align`` se queda con la mejor ventana.
    """
    return _gram_anchors(short, long) + _word_anchors(short, long)


def _word_anchors(short: str, long: str) -> list[int]:
    """Inicios de ventana votados por las palabras enteras (de 3 letras o más) de ``short``."""
    short_words, long_words = short.split(" "), long.split(" ")
    short_at, long_at = _offsets(short_words), _offsets(long_words)
    where: dict[str, list[int]] = {}
    for j, w in enumerate(long_words):
        if len(w) >= 3:
            where.setdefault(w, []).append(long_at[j])
    votes = [(pos - short_at[i], len(w) / len(where[w]))
             for i, w in enumerate(short_words) if w in where for pos in where[w]]  # fmt: skip
    return _top_starts(votes, len(short), WORD_ANCHORS)


def _top_starts(votes: list[tuple[int, float]], m: int, n: int) -> list[int]:
    """Los ``n`` inicios más votados, agrupando los votos en cubetas de ``m / 5`` caracteres."""
    bucket = max(10, m // 5)
    total: dict[int, float] = {}
    starts: dict[int, list[tuple[int, float]]] = {}
    for start, weight in votes:
        k = start // bucket
        total[k] = total.get(k, 0.0) + weight
        starts.setdefault(k, []).append((start, weight))
    score = {k: total.get(k - 1, 0) + total[k] + total.get(k + 1, 0) for k in total}
    best: list[int] = []
    for k in sorted(score, key=lambda k: -score[k]):
        if all(abs(k - other) > 1 for other in best):  # cubetas vecinas: la misma ventana
            best.append(k)
        if len(best) == n:
            break
    # Representante: la mediana ponderada de los votos de la cubeta y sus dos vecinas (las
    # tres suman su puntuación); con solo la central, el pasaje podía quedar entre dos
    # ventanas propuestas, a un lado y a otro (medido: 75 % en vez de 93 %).
    return [_weighted_median(starts.get(k - 1, []) + starts[k] + starts.get(k + 1, [])) for k in best]


def _weighted_median(values: list[tuple[int, float]]) -> int:
    values = sorted(values)
    half = sum(w for _, w in values) / 2
    acc = 0.0
    for value, weight in values:
        acc += weight
        if acc >= half:
            return value
    return values[-1][0]


def _gram_anchors(short: str, long: str) -> list[int]:
    """Inicios de ventana votados por los grupos de 4 letras.

    Cada grupo de ``GRAM`` caracteres de ``short`` que aparece en ``long`` vota por el inicio
    de ventana que lo alinearía, con menos peso cuanto más se repite en ``long``. La zona del
    pasaje real reúne los votos de casi todos sus grupos aunque el OCR haya dañado letras: una
    palabra dañada ("eonsiderado") conserva la mayoría de sus grupos. Medido: los bloques
    comunes de ``SequenceMatcher`` y los votos por palabras enteras perdían pasajes con 10–15 %
    de daño (quedaban intactas casi solo palabras comunes). Sin ningún grupo en común, bloques
    de letras.
    """
    where: dict[str, list[int]] = {}
    for j in range(len(long) - GRAM + 1):
        where.setdefault(long[j : j + GRAM], []).append(j)
    votes = []
    for i in range(len(short) - GRAM + 1):
        occurrences = where.get(short[i : i + GRAM], ())
        votes += [(pos - i, 1.0 / len(occurrences)) for pos in occurrences]
    if votes:
        return _top_starts(votes, len(short), ANCHORS)
    sm = SequenceMatcher(None, short, long, autojunk=False)
    blocks = sorted((blk for blk in sm.get_matching_blocks() if blk.size), key=lambda blk: -blk.size)
    return [b - a for a, b, _ in blocks[:ANCHORS]]


def _offsets(words: list[str]) -> list[int]:
    out, pos = [], 0
    for w in words:
        out.append(pos)
        pos += len(w) + 1
    return out


def _word_bounds(text: str, start: int, end: int) -> tuple[int, int]:
    """Lleva ``start`` y ``end`` al límite de palabra más cercano (sin espacios en los bordes)."""
    if start < len(text) and text[start] == " ":
        start += 1
    elif 0 < start < len(text) and text[start - 1] != " ":
        left = text.rfind(" ", 0, start) + 1
        right = text.find(" ", start)
        right = len(text) if right < 0 else right + 1
        start = left if start - left <= right - start else right
    if 0 < end < len(text) and text[end - 1] == " ":
        end -= 1
    elif 0 < end < len(text) and text[end] != " ":
        right = text.find(" ", end)
        right = len(text) if right < 0 else right
        left = text.rfind(" ", 0, end)
        end = right if right - end <= end - left else max(left, start)
    return start, max(start, end)


@dataclass(frozen=True)
class QuoteMatch:
    doc_id: str
    source_file: str
    title: str | None
    passage: str  # el texto del documento, tal cual
    similarity: float  # 0–100
    pages: tuple[PageRef, ...]

    @property
    def page_label(self) -> str:
        return pages_label(self.pages)


@dataclass(frozen=True)
class Verification:
    quote: str
    similarity: float  # 0–100: el mejor pasaje
    verdict: str
    matches: tuple[QuoteMatch, ...]  # pasajes con parecido ≥ 75 %, del más al menos parecido
    closest: QuoteMatch | None  # lo más parecido (aunque sea < 75 %): solo una pista
    pieces: int  # trozos en que se partió la cita


@dataclass
class _Window:
    """Texto de unas páginas seguidas de un documento."""

    doc_id: str
    source_file: str
    title: str | None
    pages: list[tuple[PageRef, int, int]]  # página, inicio y fin de su texto en ``text``
    text: str
    norm: str
    positions: list[int]


@dataclass
class _PieceMatch:
    doc_id: str
    source_file: str
    title: str | None
    start_page: int  # pdf_page donde empieza
    start_offset: int  # posición en el texto de esa página
    passage: str
    similarity: float  # 0–1
    pages: tuple[PageRef, ...]
    norm_len: int


def verify(
    conn: psycopg.Connection,
    quote: str,
    *,
    doc_ids: Sequence[str] | None = None,
    piece_chars: int = PIECE_CHARS,
) -> Verification:
    """Busca ``quote`` en la biblioteca (o en ``doc_ids``) y dice si está y dónde.

    Las citas de más de ``piece_chars`` caracteres (normalizados) se verifican por trozos.
    """
    if not normalize(quote)[0]:
        raise ValueError("Escribe la cita que quieres verificar.")
    pieces = split_pieces(quote, piece_chars)
    per_piece = [_find_piece(conn, piece, doc_ids) for piece in pieces]

    if len(pieces) == 1:
        found = [_as_match(m) for m in per_piece[0]]
    else:
        found = _combine(per_piece, [len(normalize(p)[0]) for p in pieces])
    found.sort(key=lambda m: (-m.similarity, m.doc_id, [p.pdf_page for p in m.pages]))
    best = found[0].similarity if found else 0.0
    matches = tuple(m for m in found if m.similarity >= PARTIAL_THRESHOLD)
    closest = found[0] if found and not matches else None
    return Verification(quote, best, verdict_for(best), matches, closest, len(pieces))


def _find_piece(conn, piece: str, doc_ids) -> list[_PieceMatch]:
    norm = normalize(piece)[0]
    windows = _candidate_windows(conn, piece, norm, doc_ids)
    found: list[_PieceMatch] = []
    for w in windows:
        ratio, start, end = align(norm, w.norm)
        if not w.norm or end <= start:
            continue
        o_start, o_end = w.positions[start], w.positions[end - 1] + 1
        pages = [p for p, s, e in w.pages if s < o_end and o_start < e]
        first = next(((p, s) for p, s, e in w.pages if s <= o_start < e + 1), (w.pages[0][0], w.pages[0][1]))
        found.append(_PieceMatch(
            w.doc_id, w.source_file, w.title, first[0].pdf_page, o_start - first[1],
            w.text[o_start:o_end], ratio, tuple(pages), len(norm),
        ))  # fmt: skip
    return _dedupe(found)


def _dedupe(found: list[_PieceMatch]) -> list[_PieceMatch]:
    """Un mismo pasaje encontrado desde dos fragmentos vecinos cuenta una vez (el mejor)."""
    kept: list[_PieceMatch] = []
    for m in sorted(found, key=lambda m: -m.similarity):
        if not any(
            k.doc_id == m.doc_id and k.start_page == m.start_page and abs(k.start_offset - m.start_offset) < max(20, m.norm_len // 2)
            for k in kept
        ):
            kept.append(m)
    return kept


def _as_match(m: _PieceMatch) -> QuoteMatch:
    return QuoteMatch(m.doc_id, m.source_file, m.title, m.passage, round(100 * m.similarity, 1), m.pages)


def _combine(per_piece: list[list[_PieceMatch]], lengths: list[int]) -> list[QuoteMatch]:
    """Cita en trozos: por documento, el mejor pasaje de cada trozo y la media ponderada."""
    total = sum(lengths)
    out: list[QuoteMatch] = []
    for doc_id in sorted({m.doc_id for piece in per_piece for m in piece}):
        bests = [max((m for m in piece if m.doc_id == doc_id), key=lambda m: m.similarity, default=None)
                 for piece in per_piece]  # fmt: skip
        similarity = sum(b.similarity * n for b, n in zip(bests, lengths) if b) / total
        present = [b for b in bests if b]
        pages: list[PageRef] = []
        for b in present:
            for p in b.pages:
                if p not in pages:
                    pages.append(p)
        pages.sort(key=lambda p: p.pdf_page)
        passage = " […] ".join(b.passage for b in present)
        first = present[0]
        out.append(QuoteMatch(doc_id, first.source_file, first.title, passage, round(100 * similarity, 1), tuple(pages)))
    return out


def _candidate_windows(conn, piece: str, norm: str, doc_ids) -> list[_Window]:
    params: dict = {"q": norm, "n": CANDIDATES_PER_PIECE, "words": sorted(set(norm.split()))}
    doc_filter = ""
    if doc_ids:
        doc_filter = "AND d.doc_id = ANY(%(docs)s)"
        params["docs"] = list(doc_ids)
    with word_similarity_threshold(conn, CANDIDATE_THRESHOLD):
        chunks = conn.execute(
            f"""
            SELECT c.document_id, c.pdf_page_start, c.pdf_page_end
            FROM chunks c JOIN documents d ON d.id = c.document_id
            WHERE %(q)s OPERATOR(extensions.<%%) f_unaccent(lower(c.text)) {doc_filter}
            ORDER BY extensions.word_similarity(%(q)s, f_unaccent(lower(c.text))) DESC, d.doc_id, c.chunk_index
            LIMIT %(n)s
            """,
            params,
        ).fetchall()
    # Palabras: cada una se busca con el índice (sin recalcular el texto de los fragmentos);
    # gana el fragmento con más palabras, pesadas por su rareza (idf).
    chunks += conn.execute(
        f"""
        WITH w AS (
            SELECT x, es_tsquery(x) AS q FROM unnest(%(words)s::text[]) AS x
            WHERE numnode(es_tsquery(x)) > 0
        ),
        hits AS (
            SELECT w.x, c.id, c.document_id, c.pdf_page_start, c.pdf_page_end, c.chunk_index, d.doc_id
            FROM w
            JOIN chunks c ON es_tsvector(c.text) @@ w.q
            JOIN documents d ON d.id = c.document_id
            WHERE true {doc_filter}
        ),
        df AS (SELECT x, count(*)::float8 AS n FROM hits GROUP BY x),
        total AS (SELECT greatest(count(*), 1)::float8 AS n FROM chunks)
        SELECT h.document_id, h.pdf_page_start, h.pdf_page_end
        FROM hits h JOIN df ON df.x = h.x CROSS JOIN total
        GROUP BY h.id, h.document_id, h.pdf_page_start, h.pdf_page_end, h.doc_id, h.chunk_index
        ORDER BY sum(ln(1 + total.n / df.n)) DESC, h.doc_id, h.chunk_index
        LIMIT %(n)s
        """,
        params,
    ).fetchall()
    if not chunks:
        return []
    # Una ventana por fragmento candidato: sus páginas ± las vecinas. No se unen las que se
    # solapan: en una ventana de muchas páginas las palabras comunes tapan el pasaje
    # (medido: un pasaje con 15 % de daño pasaba de 87 % a 40 % en una ventana de 10 páginas).
    merged = sorted({(document_id, max(1, first - NEIGHBOR_PAGES), last + NEIGHBOR_PAGES)
                     for document_id, first, last in chunks})  # fmt: skip

    rows = conn.execute(
        """
        SELECT w.i, d.doc_id, d.source_file, d.title, p.pdf_page, p.printed_page, p.printed_confidence,
               p.printed_needs_review, p.printed_raw, p.ocr_needs_review, coalesce(p.clean_text, '')
        FROM unnest(%s::bigint[], %s::int[], %s::int[]) WITH ORDINALITY AS w(doc, first, last, i)
        JOIN documents d ON d.id = w.doc
        JOIN pages p ON p.document_id = w.doc AND p.pdf_page BETWEEN w.first AND w.last
        ORDER BY w.i, p.pdf_page
        """,
        ([m[0] for m in merged], [m[1] for m in merged], [m[2] for m in merged]),
    ).fetchall()
    windows: dict[int, _Window] = {}
    for i, doc_id, source_file, title, pdf_page, printed, conf, review, raw, ocr_review, text in rows:
        w = windows.setdefault(i, _Window(doc_id, source_file, title, [], "", "", []))
        start = len(w.text) + (1 if w.text else 0)
        w.text = f"{w.text}\n{text}" if w.text else text
        w.pages.append((PageRef(pdf_page, printed, conf, review, raw, ocr_review), start, start + len(text)))
    for w in windows.values():
        w.norm, w.positions = normalize(w.text)
    return list(windows.values())
