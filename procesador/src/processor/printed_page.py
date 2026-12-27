"""Detección de la página impresa (la que se cita en la tesis), distinta de la página del PDF.

Regla del proyecto: **mejor nulo que equivocado**. Si la detección duda, printed_page = None
y la página se marca needs_review. Un número dudoso nunca sale con confianza alta.

Qué significa cada confianza:
- **Alta** = el número se leyó limpio **en la capa de texto** y la secuencia de páginas lo confirma.
  No garantiza que el número se vea impreso en la imagen: hay PDF que guardan en la capa de texto un
  número invisible (caso *Investigación en educación*, Restrepo, PDF 3 y 77, verificado el 27 dic.
  2026). En esos casos el valor encaja con la secuencia, pero en la página no se ve.
- **Inferida** = hubo que corregir caracteres, o el número se dedujo solo de las páginas vecinas.

Algoritmo:
1. Candidatos: números (arábigos o romanos) al inicio o al final de las 2 primeras y 2 últimas
   líneas de cada página. Tolera ruido de OCR: dígitos separados ("12 2"), O/I/l en lugar de 0/1,
   números pegados a letras ("72RESPUESTAS"). Un candidato solo cuenta si cumple las dos condiciones
   siguientes (Paso 4, tarea 7: en un informe sin números de página, los puntos de una lista y los
   números de fila de una tabla salían como páginas seguras):
   - **franja:** la línea está en el encabezado (termina en el HEADER_BAND superior de la página) o en
     el pie (empieza en el FOOTER_BAND inferior), nunca en el cuerpo;
   - **línea de número:** la línea es corta (sin letras aparte del número y con, como mucho,
     SHORT_LINE_EXTRA signos más: "12", "| 28", "91.") o su texto, sin cifras, se repite en al menos
     MIN_TEXT_REPEATS páginas ("44 RESPUESTAS", "28 | EDICIÓN 146"), con tolerancia a errores de OCR.
2. Apoyo: un candidato solo cuenta si forma parte de una racha de al menos MIN_RUN páginas con
   candidatos del mismo estilo y el mismo desfase (printed - pdf_page), cada una a distancia
   <= SUPPORT_WINDOW de la anterior (así una página sin número dentro de la racha no la corta).
3. Monotonía: de los candidatos apoyados se conserva la secuencia estrictamente creciente más larga
   (como máximo uno por página). Así se descartan notas al pie y números mal leídos.
   Confianza alta solo si la lectura es limpia; si hubo que corregir caracteres ("13 O", "I 33",
   "12 2"), la página queda inferida aunque la secuencia la confirme (R2: el investigador debe saberlo).
4. Inferencia: una página sin ancla recibe un número solo si está entre dos anclas con el MISMO
   desfase y estilo, a distancia <= MAX_INTERPOLATION_GAP. Nunca se extrapola antes de la primera
   ni después de la última ancla.
5. Ajuste manual por documento (archivo JSON): pisa todo lo anterior.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, replace
from difflib import SequenceMatcher
from enum import Enum
from pathlib import Path
from typing import Literal

from processor.extract import PageText

Style = Literal["arabic", "roman"]

SUPPORT_WINDOW = 2
MIN_RUN = 3  # páginas seguidas (con huecos de una página como mucho) que confirman un desfase
MAX_INTERPOLATION_GAP = 10
EDGE_LINES = 2
# Franjas medidas en los cinco documentos de prueba (27 dic. 2026): los números reales terminan como
# mucho en 0,141 (encabezado de El oficio) o empiezan como poco en 0,896 (pie de Respuestas).
HEADER_BAND = 0.20  # la línea termina en el 20 % superior de la página
FOOTER_BAND = 0.80  # la línea empieza en el 20 % inferior
SHORT_LINE_EXTRA = 3  # signos que puede tener una línea corta aparte del número ("| 28", "- 12 -")
# Páginas en las que debe repetirse el texto que acompaña al número. Con 3, los títulos de capítulos
# cortos (dos páginas en Respuestas) perdían su número sin ganar seguridad: medido el 27 dic. 2026.
MIN_TEXT_REPEATS = 2
MIN_SIGNATURE_LEN = 4
TEXT_SIMILARITY = 0.85
# Arreglo B (decisión del 27 dic. 2026; caso History of Spanish Literature): un encabezado cuyo título
# cambia en cada página también cuenta si sus primeras o sus últimas palabras ("PERIOD I", "CHAP XIII")
# se repiten en MIN_PIECE_REPEATS páginas o más.
HEADER_PIECE_WORDS = 2
MIN_PIECE_REPEATS = 3
# Arreglo A (decisión del 27 dic. 2026; caso Biblioteca hispano americana): adornos alrededor de un
# número que ocupa toda la línea ("-49-", "- 49 -", "[49]", "(49)", "— xii —").
_DECORATION = "-\u2013\u2014[]() "
MAX_ARABIC = 3000
# Aviso al final de procesar (decisión del 27 dic. 2026): tramos de páginas nulas seguidas de este
# largo o más. En los documentos de prueba los preliminares sin número miden 8–21 páginas; los dos
# tomos de la Biblioteca hispano americana dejan 494 seguidas.
LONG_NULL_RUN = 30
MAX_ROMAN = 100

_STYLE_RANK = {"roman": 0, "arabic": 1}
_DIGITLIKE = re.compile(r"^[0-9OoIl]+[.,]?$")
_GLUED_START = re.compile(r"^(\d{1,4})[^\W\d]")
_GLUED_END = re.compile(r"[^\W\d](\d{1,4})[.,]?$")
_ROMAN_TOKEN = re.compile(r"^(?:[ivxlcdm]+|[IVXLCDM]+)[.,]?$")
_OCR_DIGITS = str.maketrans({"O": "0", "o": "0", "I": "1", "l": "1"})
_NUMBER_RAW = re.compile(r"^[0-9OoIl.,\s]+$")
_SPACES = re.compile(r"\s+")


class Confidence(str, Enum):
    HIGH = "high"  # lectura limpia del número en la página, confirmada por la secuencia
    # Hubo que corregir caracteres ("13 O" → 130, "12 2" → 122) aunque la secuencia lo confirme,
    # o el número se dedujo solo de las páginas vecinas.
    INFERRED = "inferred"
    MANUAL = "manual"  # fijado por el ajuste manual del documento
    NONE = "none"  # no se pudo determinar


@dataclass(frozen=True)
class Candidate:
    value: int
    style: Style
    raw: str
    clean: bool = True  # False si hubo que convertir letras en dígitos o unir grupos separados
    uppercase: bool = False  # solo para romanos
    line_index: int | None = None
    is_topmost_line: bool = False
    in_band: bool = True  # la línea está en la franja de encabezado o de pie
    signature: str = ""  # texto de la línea sin cifras (ver header_signature)
    short_line: bool = False  # la línea es solo el número, con pocos signos más


@dataclass(frozen=True)
class PrintedPage:
    pdf_page: int
    printed_page: str | None  # etiqueta para citar: "44", "xii"
    printed_value: int | None  # valor numérico (romanos convertidos)
    style: Style | None
    confidence: Confidence
    needs_review: bool
    source_line: int | None  # índice en PageText.lines de la línea con el número usado
    raw: str | None = None  # texto del número tal como aparece en la página


@dataclass(frozen=True)
class ManualRule:
    pdf_from: int
    pdf_to: int
    first_printed: str | None  # "39", "v"… o None para forzar nulo
    note: str = ""


# ---------------------------------------------------------------- números romanos


_ROMAN_VALUES = [
    (1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"),
    (50, "l"), (40, "xl"), (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i"),
]  # fmt: skip


def int_to_roman(value: int) -> str:
    out = []
    for amount, symbol in _ROMAN_VALUES:
        while value >= amount:
            out.append(symbol)
            value -= amount
    return "".join(out)


def roman_to_int(text: str) -> int | None:
    """Valor de un romano en forma canónica; None si no lo es."""
    lower = text.lower()
    if not lower or not set(lower) <= set("ivxlcdm"):
        return None
    total, i = 0, 0
    for amount, symbol in _ROMAN_VALUES:
        while lower.startswith(symbol, i):
            total += amount
            i += len(symbol)
    if i != len(lower) or total == 0 or int_to_roman(total) != lower:
        return None
    return total


# ---------------------------------------------------------------- candidatos


def _arabic_from_tokens(tokens: list[str]) -> list[tuple[int, str, bool]]:
    """tokens: los del borde, empezando por el más externo. Devuelve (valor, texto crudo, limpio)."""
    found: list[tuple[int, str, bool]] = []
    if not tokens:
        return found
    edge = tokens[0]

    def digitlike(tok: str) -> bool:
        if not _DIGITLIKE.match(tok):
            return False
        core = tok.rstrip(".,")
        return any(ch.isdigit() for ch in core) or len(core) == 1

    if digitlike(edge):
        core = edge.rstrip(".,")
        if any(ch.isdigit() for ch in core):
            found.append((int(core.translate(_OCR_DIGITS)), edge, core.isdigit()))
        if len(tokens) > 1 and digitlike(tokens[1]):
            # tokens[1] está más hacia dentro de la línea: "19 9" → "19" + "9"
            joined = tokens[1].rstrip(".,") + core
            if any(ch.isdigit() for ch in joined) and len(joined) <= 4:
                found.append((int(joined.translate(_OCR_DIGITS)), f"{tokens[1]} {edge}", False))
    return found


def _undecorated(text: str) -> str:
    """Si la línea es solo un número con adornos ("-49-", "[49]"), el número; si no, la línea igual."""
    stripped = text.strip()
    core = stripped.strip(_DECORATION)
    if core and core != stripped and not any(ch.isspace() for ch in core):
        return core
    return text


def edge_candidates(text: str) -> list[Candidate]:
    """Candidatos a número de página al inicio y al final de una línea."""
    tokens = _undecorated(text).split()
    if not tokens:
        return []
    out: list[Candidate] = []

    # Final de la línea: tokens desde el último hacia dentro.
    end_tokens = list(reversed(tokens[-2:]))
    for value, raw, clean in _arabic_from_tokens(end_tokens):
        out.append(Candidate(value, "arabic", raw, clean=clean))
    # Inicio de la línea: el orden de unión es el natural ("12 2" → 122).
    if len(tokens) > 1:
        start = tokens[:2]
        if _DIGITLIKE.match(start[0]):
            core0 = start[0].rstrip(".,")
            if any(ch.isdigit() for ch in core0):
                out.append(
                    Candidate(int(core0.translate(_OCR_DIGITS)), "arabic", start[0], clean=core0.isdigit())
                )
            if _DIGITLIKE.match(start[1]):
                core1 = start[1].rstrip(".,")
                joined = core0 + core1
                if (len(core1) == 1 or any(ch.isdigit() for ch in core1)) and any(
                    ch.isdigit() for ch in joined
                ) and len(joined) <= 4:
                    out.append(
                        Candidate(
                            int(joined.translate(_OCR_DIGITS)), "arabic", f"{start[0]} {start[1]}", clean=False
                        )
                    )

    # Números pegados a letras.
    m = _GLUED_START.match(tokens[0])
    if m:
        out.append(Candidate(int(m.group(1)), "arabic", tokens[0]))
    m = _GLUED_END.search(tokens[-1])
    if m:
        out.append(Candidate(int(m.group(1)), "arabic", tokens[-1]))

    # Romanos: un token completo en el borde.
    for tok in {tokens[0], tokens[-1]}:
        if _ROMAN_TOKEN.match(tok):
            core = tok.rstrip(".,")
            value = roman_to_int(core)
            if value is not None and value <= MAX_ROMAN:
                out.append(Candidate(value, "roman", tok, uppercase=core.isupper()))

    # Filtrar rangos y duplicados (ante un mismo valor, se prefiere la lectura limpia).
    unique: dict[tuple[int, str], Candidate] = {}
    for c in out:
        if c.style == "arabic" and not 1 <= c.value <= MAX_ARABIC:
            continue
        key = (c.value, c.style)
        if key not in unique or (c.clean and not unique[key].clean):
            unique[key] = c
    return list(unique.values())


def header_signature(text: str) -> str:
    """Firma de un encabezado: sin números, tildes ni puntuación; conserva mayúsculas."""
    decomposed = unicodedata.normalize("NFKD", text)
    letters = "".join(ch if ch.isalpha() or ch.isspace() else " " for ch in decomposed if not unicodedata.combining(ch))
    return _SPACES.sub(" ", letters).strip()


def is_short_line(text: str, raw: str) -> bool:
    """La línea es solo el número: sin letras aparte de él y con pocos signos más ("| 28", "91.").

    Un número pegado a un título ("72RESPUESTAS") no es una línea corta: su texto cuenta como
    texto acompañante.
    """
    is_number = _NUMBER_RAW.match(raw) or _ROMAN_TOKEN.match(raw.strip())
    if not is_number:
        return False
    rest = text.replace(raw, " ", 1)
    if any(ch.isalpha() for ch in rest):
        return False
    return len("".join(rest.split())) <= SHORT_LINE_EXTRA


def in_band(line) -> bool:
    """La línea está en la franja de encabezado o de pie (posiciones normalizadas, 0 = arriba)."""
    return line.bottom <= HEADER_BAND or line.top >= FOOTER_BAND


def _page_candidates(page: PageText) -> list[Candidate]:
    order = sorted(range(len(page.lines)), key=lambda i: page.lines[i].top)
    if not order:
        return []
    edge = order[:EDGE_LINES] + [i for i in order[-EDGE_LINES:] if i not in order[:EDGE_LINES]]
    out: list[Candidate] = []
    for i in edge:
        line = page.lines[i]
        signature = header_signature(line.text)
        for c in edge_candidates(line.text):
            out.append(
                Candidate(
                    c.value, c.style, c.raw, c.clean, c.uppercase,
                    line_index=i, is_topmost_line=(i == order[0]), in_band=in_band(line),
                    signature=signature, short_line=is_short_line(line.text, c.raw),
                )  # fmt: skip
            )
    return out


def _repeated_signatures(candidates: dict[int, list[Candidate]], min_repeats: int) -> set[str]:
    """Firmas de líneas con número que se repiten (iguales o parecidas) en min_repeats páginas o más."""
    pages_by_sig: dict[str, set[int]] = {}
    for n, cands in candidates.items():
        for c in cands:
            if c.in_band and len(c.signature) >= MIN_SIGNATURE_LEN:
                pages_by_sig.setdefault(c.signature, set()).add(n)
    sigs = sorted(pages_by_sig)
    repeated: set[str] = set()
    for sig in sigs:
        pages = set(pages_by_sig[sig])
        if len(pages) < min_repeats:
            for other in sigs:
                if other == sig or pages_by_sig[other] <= pages:
                    continue
                matcher = SequenceMatcher(None, sig, other)
                if (
                    matcher.real_quick_ratio() >= TEXT_SIMILARITY
                    and matcher.quick_ratio() >= TEXT_SIMILARITY
                    and matcher.ratio() >= TEXT_SIMILARITY
                ):
                    pages |= pages_by_sig[other]
                    if len(pages) >= min_repeats:
                        break
        if len(pages) >= min_repeats:
            repeated.add(sig)

    # Arreglo B: principio o final del texto repetido en MIN_PIECE_REPEATS páginas o más.
    pages_by_piece: dict[str, set[int]] = {}
    for sig, pages in pages_by_sig.items():
        for piece in _signature_pieces(sig):
            pages_by_piece.setdefault(piece, set()).update(pages)
    for sig in sigs:
        if any(len(pages_by_piece[piece]) >= MIN_PIECE_REPEATS for piece in _signature_pieces(sig)):
            repeated.add(sig)
    return repeated


def _signature_pieces(sig: str) -> set[str]:
    """Las primeras y las últimas HEADER_PIECE_WORDS palabras de una firma (si tiene más que eso)."""
    words = sig.split()
    if len(words) <= HEADER_PIECE_WORDS:
        return set()
    pieces = {" ".join(words[:HEADER_PIECE_WORDS]), " ".join(words[-HEADER_PIECE_WORDS:])}
    return {p for p in pieces if len(p.replace(" ", "")) >= MIN_SIGNATURE_LEN}


def _page_number_like(c: Candidate, repeated: set[str]) -> bool:
    """Condiciones del paso 1: franja y línea de número (corta o con texto repetido)."""
    return c.in_band and (c.short_line or c.signature in repeated)


def _prefer_clean(chosen: Candidate, options: list[Candidate]) -> Candidate:
    """Entre candidatos de la misma página con el mismo valor, la lectura limpia."""
    same = [c for c in options if c.style == chosen.style and c.value == chosen.value]
    return next((c for c in same if c.clean), chosen)


def _reading_confidence(c: Candidate) -> Confidence:
    return Confidence.HIGH if c.clean else Confidence.INFERRED


# ---------------------------------------------------------------- detección


def _label(value: int, style: Style, uppercase: bool) -> str:
    if style == "arabic":
        return str(value)
    roman = int_to_roman(value)
    return roman.upper() if uppercase else roman


def _longest_increasing(items: list[tuple[int, Candidate]]) -> list[tuple[int, Candidate]]:
    """Secuencia más larga con páginas y valores (estilo, valor) estrictamente crecientes."""
    items = sorted(items, key=lambda it: (it[0], _STYLE_RANK[it[1].style], it[1].value))
    keys = [(_STYLE_RANK[c.style], c.value) for _, c in items]
    best = [1] * len(items)
    prev = [-1] * len(items)
    for i in range(len(items)):
        for j in range(i):
            if items[j][0] < items[i][0] and keys[j] < keys[i] and best[j] + 1 > best[i]:
                best[i] = best[j] + 1
                prev[i] = j
    if not items:
        return []
    i = max(range(len(items)), key=lambda k: (best[k], -k))
    chain = []
    while i != -1:
        chain.append(items[i])
        i = prev[i]
    return list(reversed(chain))


def _apply_manual_rules(results: dict[int, PrintedPage], rules: list[ManualRule]) -> None:
    for rule in rules:
        first = rule.first_printed
        if first is None:
            style, start, upper = None, None, False
        elif first.isdigit():
            style, start, upper = "arabic", int(first), False
        else:
            style, start, upper = "roman", roman_to_int(first), first.isupper()
        for offset, n in enumerate(range(rule.pdf_from, rule.pdf_to + 1)):
            if n not in results:
                continue
            if start is None:
                results[n] = PrintedPage(n, None, None, None, Confidence.MANUAL, False, None)
            else:
                value = start + offset
                results[n] = PrintedPage(
                    n, _label(value, style, upper), value, style, Confidence.MANUAL, False, None
                )


def _runs(pages: set[int], window: int) -> dict[int, int]:
    """Tamaño de la racha de cada página: páginas seguidas, con saltos de como mucho `window`."""
    ordered = sorted(pages)
    size: dict[int, int] = {}
    start = 0
    for i in range(1, len(ordered) + 1):
        if i == len(ordered) or ordered[i] - ordered[i - 1] > window:
            for q in ordered[start:i]:
                size[q] = i - start
            start = i
    return size


def detect_printed_pages(
    pages: list[PageText],
    manual_rules: list[ManualRule] | None = None,
    support_window: int = SUPPORT_WINDOW,
    max_gap: int = MAX_INTERPOLATION_GAP,
    min_run: int = MIN_RUN,
) -> list[PrintedPage]:
    all_candidates = {p.pdf_page: _page_candidates(p) for p in pages}

    # 1. Solo los candidatos con aspecto de número de página (franja y línea de número).
    repeated = _repeated_signatures(all_candidates, MIN_TEXT_REPEATS)
    candidates = {n: [c for c in cands if _page_number_like(c, repeated)] for n, cands in all_candidates.items()}

    # 2. Apoyo: rachas de al menos min_run páginas con el mismo desfase.
    offsets: dict[tuple[str, int], set[int]] = {}
    for n, cands in candidates.items():
        for c in cands:
            offsets.setdefault((c.style, c.value - n), set()).add(n)
    run_size = {key: _runs(pages_with_offset, support_window) for key, pages_with_offset in offsets.items()}
    supported: list[tuple[int, Candidate]] = []
    for n, cands in candidates.items():
        for c in cands:
            if run_size[(c.style, c.value - n)][n] >= min_run:
                supported.append((n, c))

    # 3. Monotonía.
    anchors = {n: _prefer_clean(c, candidates[n]) for n, c in _longest_increasing(supported)}

    # 4. Anclas e inferencia. Alta solo si la lectura es limpia.
    results: dict[int, PrintedPage] = {}
    anchor_pages = sorted(anchors)
    for p in pages:
        n = p.pdf_page
        if n in anchors:
            c = anchors[n]
            results[n] = PrintedPage(
                n, _label(c.value, c.style, c.uppercase), c.value, c.style,
                _reading_confidence(c), False, c.line_index, c.raw,
            )  # fmt: skip
            continue
        before = [a for a in anchor_pages if a < n]
        after = [a for a in anchor_pages if a > n]
        inferred: PrintedPage | None = None
        if before and after:
            a, b = anchors[before[-1]], anchors[after[0]]
            same_offset = a.value - before[-1] == b.value - after[0]
            if a.style == b.style and same_offset and after[0] - before[-1] <= max_gap:
                value = a.value + (n - before[-1])
                own = [c for c in candidates[n] if c.style == a.style and c.value == value]
                if own:
                    c = _prefer_clean(own[0], own)
                    inferred = PrintedPage(
                        n, _label(value, c.style, a.uppercase), value, c.style,
                        _reading_confidence(c), False, c.line_index, c.raw,
                    )  # fmt: skip
                else:
                    # Un número en la línea superior que no encaja: se marca para revisar, aunque no
                    # cumpla las condiciones del paso 1 (R2: mejor avisar de más que de menos).
                    loose = [c for c in all_candidates[n] if c.in_band and c.style == a.style and c.value == value]
                    contradicts = any(
                        c.is_topmost_line and c.in_band and c not in loose for c in all_candidates[n]
                    )
                    # Una línea de la franja con justo el número deducido (p. ej. un encabezado que
                    # no se repite) no cuenta como lectura, pero se señala para que la limpieza la
                    # quite del texto de los fragmentos, como antes de las condiciones del paso 1.
                    line = _prefer_clean(loose[0], loose).line_index if loose else None
                    inferred = PrintedPage(
                        n, _label(value, a.style, a.uppercase), value, a.style,
                        Confidence.INFERRED, contradicts, line, None,
                    )  # fmt: skip
        results[n] = inferred or PrintedPage(n, None, None, None, Confidence.NONE, True, None)

    # 5. Ajuste manual.
    if manual_rules:
        _apply_manual_rules(results, manual_rules)
    return [results[p.pdf_page] for p in pages]


def merge_forced_printed(
    layer: list[PrintedPage], ocr: list[PrintedPage], forced: set[int] | frozenset[int]
) -> list[PrintedPage]:
    """Página impresa de un documento con OCR forzado (decisión del 27 dic. 2026).

    ``layer`` se detectó con la capa original (en las páginas forzadas, con sus líneas del borde) y
    ``ocr`` con el texto del OCR. Vale la detección con la capa. En una página forzada que la tiene:
    - si los dos dan números distintos, nula y por verificar, nunca uno de los dos;
    - si dan el mismo, la lectura de la capa, con la línea del OCR que lleva el número (la que la
      limpieza quita del texto de los fragmentos);
    - si el OCR no da número, el de la capa, sin línea que quitar.
    El ajuste manual no se toca.
    """
    merged: list[PrintedPage] = []
    for a, b in zip(layer, ocr, strict=True):
        if a.pdf_page not in forced or a.confidence is Confidence.MANUAL:
            merged.append(a)
        elif a.printed_page is not None and b.printed_page is not None and a.printed_page != b.printed_page:
            merged.append(PrintedPage(a.pdf_page, None, None, None, Confidence.NONE, True, None))
        elif a.printed_page is not None and b.printed_page == a.printed_page:
            merged.append(replace(a, source_line=b.source_line))
        else:
            merged.append(replace(a, source_line=None))
    return merged


def long_null_runs(results: list[PrintedPage], min_len: int = LONG_NULL_RUN) -> list[tuple[int, int]]:
    """Tramos (PDF inicial, PDF final) de min_len páginas o más seguidas sin página impresa.

    Mejora futura (anotada en CLAUDE.md): detectar por tramos la numeración que vuelve a empezar
    (varios tomos en un PDF). Por ahora se avisa y se resuelve con el ajuste manual.
    """
    runs: list[tuple[int, int]] = []
    start: int | None = None
    previous: int | None = None
    for r in results:
        if r.printed_page is None and start is not None and previous == r.pdf_page - 1:
            previous = r.pdf_page
            continue
        if start is not None and previous - start + 1 >= min_len:
            runs.append((start, previous))
        start, previous = (r.pdf_page, r.pdf_page) if r.printed_page is None else (None, None)
    if start is not None and previous - start + 1 >= min_len:
        runs.append((start, previous))
    return runs


# ---------------------------------------------------------------- archivo de ajuste manual


def load_manual_rules(path: str | Path) -> list[ManualRule]:
    """Lee el ajuste manual de un documento.

    Formato: {"rules": [{"pdf_from": 36, "pdf_to": 36, "first_printed": "39", "note": "..."}]}
    first_printed: número arábigo, romano, o null para forzar "sin página".
    """
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    rules: list[ManualRule] = []
    for i, raw in enumerate(data.get("rules", []), start=1):
        pdf_from, pdf_to = int(raw["pdf_from"]), int(raw["pdf_to"])
        first = raw.get("first_printed")
        if pdf_from < 1 or pdf_to < pdf_from:
            raise ValueError(f"Regla {i}: rango de páginas inválido ({pdf_from}–{pdf_to})")
        if first is not None:
            first = str(first)
            if not first.isdigit() and roman_to_int(first) is None:
                raise ValueError(f"Regla {i}: '{first}' no es un número arábigo ni romano válido")
        rules.append(ManualRule(pdf_from, pdf_to, first, str(raw.get("note", ""))))
    return rules
