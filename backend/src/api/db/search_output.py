"""Texto que muestran los comandos ``buscar`` y ``verificar`` de ``python -m api.db``.

Funciones puras (sin base de datos): reciben el resultado de :func:`api.search.engine.search`
o de :func:`api.search.verify.verify` y devuelven las líneas que se imprimen, en español.

- La página sale siempre con su etiqueta completa (:mod:`api.search.pages`): una página
  inferida o sin número nunca aparece como segura (regla "mejor nulo que equivocado").
- Las palabras resaltadas se marcan con ``**`` (la consola no tiene negrita fiable).
"""

from __future__ import annotations

from typing import Sequence

from api.search.engine import APPROX_CUT, APPROXIMATE, UNRANKED, UNRANKED_ORDER, Hit, SearchResult
from api.search.verify import (
    MATCH_THRESHOLD,
    NOT_FOUND,
    PARTIAL_THRESHOLD,
    QuoteMatch,
    Verification,
    verdict_for,
)

EXCERPT_CHARS = 360  # largo del extracto de un fragmento
MARK = "**"


def _thousands(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def number(value: float, decimals: int = 1) -> str:
    """Número con coma decimal: 93.04 → "93,0"."""
    return f"{value:.{decimals}f}".replace(".", ",")


def _merge(spans: Sequence[tuple[int, int]]) -> list[tuple[int, int]]:
    merged: list[tuple[int, int]] = []
    for a, b in sorted(spans):
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return merged


def _window(text: str, highlights: list[tuple[int, int]], width: int) -> tuple[int, int]:
    """Tramo de unos ``width`` caracteres alrededor del primer resaltado, en límites de palabra."""
    if len(text) <= width:
        return 0, len(text)
    first = highlights[0][0] if highlights else 0
    start = max(0, first - width // 3)
    end = min(len(text), start + width)
    start = max(0, end - width)
    if start > 0:
        space = text.find(" ", start, first if highlights else start + 30)
        if space != -1:
            start = space + 1
    if end < len(text):
        last = highlights[0][1] if highlights and highlights[0][1] <= end else start
        space = text.rfind(" ", max(start, last), end)
        if space != -1:
            end = space
    return start, end


def excerpt(text: str, highlights: Sequence[tuple[int, int]], *, width: int = EXCERPT_CHARS,
            full: bool = False) -> str:
    """Extracto del texto con los resaltados entre ``**``, en una sola línea.

    Con ``full`` se devuelve el texto entero. Un extracto cortado lleva "…" en el lado cortado.
    """
    spans = _merge([(a, b) for a, b in highlights if b > a])
    start, end = (0, len(text)) if full else _window(text, spans, width)
    parts: list[str] = []
    pos = start
    for a, b in spans:
        a, b = max(a, start), min(b, end)
        if b <= a:
            continue
        parts += [text[pos:a], MARK, text[a:b], MARK]
        pos = b
    parts.append(text[pos:end])
    body = " ".join("".join(parts).split())
    return ("…" if start > 0 else "") + body + ("…" if end < len(text) else "")


def _document(title: str | None, source_file: str) -> str:
    return f"{title} ({source_file})" if title else source_file


def _ocr_review_lines(pages) -> list[str]:
    """Aviso de las páginas cuyo OCR dejó líneas con tinta sin leer (migración 0017)."""
    marked = [p.pdf_page for p in pages if p.ocr_review]
    if not marked:
        return []
    where = ", ".join(str(n) for n in marked)
    return [f"     OCR por verificar (PDF {where}): puede faltar texto; revisa la imagen de la página."]


def _hit_lines(n: int, hit: Hit, *, full: bool) -> list[str]:
    if hit.source == APPROXIMATE:
        how = f"{APPROXIMATE} · parecido {number((hit.similarity or 0) * 100, 0)} %"
    elif hit.score is None:
        how = f"{hit.source} · {UNRANKED}"
    else:
        how = f"{hit.source} · relevancia {number(hit.score, 2)}"
    return [
        f"{n:>3}. {hit.ref} · {hit.page_label} · {how}",
        f"     {_document(hit.title, hit.source_file)}",
        *_ocr_review_lines(hit.match_pages or hit.pages),
        f"     {excerpt(hit.text, hit.highlights, full=full)}",
    ]


def search_lines(result: SearchResult, *, limit: int, approximate: bool, synonyms: bool,
                 full: bool = False) -> list[str]:
    """Líneas del comando ``buscar``."""
    lines = [f"Aviso: {w}" for w in result.warnings]
    if not synonyms:
        lines.append("Sinónimos: desactivados.")
    lines += [f"Sinónimos: {note}" for note in result.notes]

    exact = sum(1 for h in result.hits if h.source != APPROXIMATE)
    shown_approx = len(result.hits) - exact
    if not approximate:
        approx = "búsqueda aproximada desactivada"
    elif result.approximate_status == APPROX_CUT:
        approx = "búsqueda aproximada cortada por tiempo"
    elif result.approximate_total is None:
        approx = f"aproximadas sin calcular (las exactas llenan los {limit} puestos)"
    else:
        approx = f"{result.approximate_total} fragmento(s) más solo por la búsqueda aproximada"
    total = ("hasta " if result.total_is_upper_bound else "") + f"{result.total}"
    lines.append(f"Coincidencias por palabras: {total} fragmento(s); {approx}.")
    if not result.hits:
        lines.append("Sin resultados.")
        return lines
    lines.append("Orden: por relevancia." if result.ranked else f"Orden: {UNRANKED} ({UNRANKED_ORDER}).")
    if result.doc_counts:
        lines.append("Por documento (usa --doc para buscar solo en uno):")
        upto = "hasta " if result.total_is_upper_bound else ""
        lines += [
            f"  {c.doc_id} · {_document(c.title, c.source_file)}: {upto}{_thousands(c.count)}"
            for c in result.doc_counts
        ]
    lines.append(
        f"Se muestran {len(result.hits)}: {exact} exacta(s)"
        + (f" y {shown_approx} aproximada(s), siempre después de las exactas." if shown_approx else ".")
    )
    for n, hit in enumerate(result.hits, start=1):
        lines.append("")
        lines += _hit_lines(n, hit, full=full)
    return lines


def _match_lines(n: int | None, m: QuoteMatch) -> list[str]:
    head = f"{n:>3}. " if n is not None else "     "
    return [
        f"{head}{m.doc_id} · {m.page_label} · parecido {number(m.similarity)} % · {verdict_for(m.similarity)}",
        f"     {_document(m.title, m.source_file)}",
        *_ocr_review_lines(m.pages),
        f"     Pasaje: «{' '.join(m.passage.split())}»",
    ]


def verification_lines(v: Verification) -> list[str]:
    """Líneas del comando ``verificar``."""
    size = len(" ".join(v.quote.split()))
    pieces = "" if v.pieces == 1 else f"; se verificó en {v.pieces} trozos"
    lines = [
        f"Cita: {size} caracteres{pieces}. Se busca tal cual (sin sinónimos).",
        f"Veredicto: {v.verdict} · parecido {number(v.similarity)} %",
    ]
    threshold = number(PARTIAL_THRESHOLD, 0)
    if v.matches:
        lines.append(f"Apariciones con {threshold} % o más: {len(v.matches)}")
        for n, m in enumerate(v.matches, start=1):
            lines.append("")
            lines += _match_lines(n, m)
    else:
        lines.append(f"Ninguna aparición llega al {threshold} %.")
        if v.closest is not None:
            lines.append("Lo más parecido (solo una pista: la cita queda no verificada):")
            lines += _match_lines(None, v.closest)
            if any(p.ocr_review for p in v.closest.pages):
                lines.append(
                    "     En esa página el OCR dejó líneas sin leer: «no encontrada» puede deberse al "
                    "escaneo. Mira la imagen de la página antes de descartar la cita."
                )
    if any(m.similarity < MATCH_THRESHOLD for m in v.matches):
        lines.append("")
        lines.append(
            "Las apariciones «coincide en parte: revisar» hay que mirarlas en el documento: "
            "puede ser un error de OCR o una diferencia real."
        )
    return lines
