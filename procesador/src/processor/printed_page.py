"""Detección de la página impresa (la que se cita en la tesis), distinta de la página del PDF.

Regla del proyecto: **mejor nulo que equivocado**. Si la detección duda, printed_page = None
y la página se marca needs_review. Un número dudoso nunca sale con confianza alta.

Algoritmo:
1. Candidatos: números (arábigos o romanos) al inicio o al final de las 2 primeras y 2 últimas
   líneas de cada página. Tolera ruido de OCR: dígitos separados ("12 2"), O/I/l en lugar de 0/1,
   números pegados a letras ("72RESPUESTAS").
2. Apoyo: un candidato solo cuenta si otra página a distancia <= SUPPORT_WINDOW tiene un candidato
   del mismo estilo con el mismo desfase (printed - pdf_page).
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
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Literal

from processor.extract import PageText

Style = Literal["arabic", "roman"]

SUPPORT_WINDOW = 2
MAX_INTERPOLATION_GAP = 10
EDGE_LINES = 2
MAX_ARABIC = 3000
MAX_ROMAN = 100

_STYLE_RANK = {"roman": 0, "arabic": 1}
_DIGITLIKE = re.compile(r"^[0-9OoIl]+[.,]?$")
_GLUED_START = re.compile(r"^(\d{1,4})[^\W\d]")
_GLUED_END = re.compile(r"[^\W\d](\d{1,4})[.,]?$")
_ROMAN_TOKEN = re.compile(r"^(?:[ivxlcdm]+|[IVXLCDM]+)[.,]?$")
_OCR_DIGITS = str.maketrans({"O": "0", "o": "0", "I": "1", "l": "1"})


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


def edge_candidates(text: str) -> list[Candidate]:
    """Candidatos a número de página al inicio y al final de una línea."""
    tokens = text.split()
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


def _page_candidates(page: PageText) -> list[Candidate]:
    order = sorted(range(len(page.lines)), key=lambda i: page.lines[i].top)
    if not order:
        return []
    edge = order[:EDGE_LINES] + [i for i in order[-EDGE_LINES:] if i not in order[:EDGE_LINES]]
    out: list[Candidate] = []
    for i in edge:
        for c in edge_candidates(page.lines[i].text):
            out.append(
                Candidate(
                    c.value, c.style, c.raw, c.clean, c.uppercase,
                    line_index=i, is_topmost_line=(i == order[0]),
                )  # fmt: skip
            )
    return out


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


def detect_printed_pages(
    pages: list[PageText],
    manual_rules: list[ManualRule] | None = None,
    support_window: int = SUPPORT_WINDOW,
    max_gap: int = MAX_INTERPOLATION_GAP,
) -> list[PrintedPage]:
    candidates = {p.pdf_page: _page_candidates(p) for p in pages}

    # 2. Apoyo entre páginas vecinas.
    offsets: dict[tuple[str, int], set[int]] = {}
    for n, cands in candidates.items():
        for c in cands:
            offsets.setdefault((c.style, c.value - n), set()).add(n)
    supported: list[tuple[int, Candidate]] = []
    for n, cands in candidates.items():
        for c in cands:
            pages_with_offset = offsets[(c.style, c.value - n)]
            if any(q != n and abs(q - n) <= support_window for q in pages_with_offset):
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
                    contradicts = any(c.is_topmost_line for c in candidates[n])
                    inferred = PrintedPage(
                        n, _label(value, a.style, a.uppercase), value, a.style,
                        Confidence.INFERRED, contradicts, None, None,
                    )  # fmt: skip
        results[n] = inferred or PrintedPage(n, None, None, None, Confidence.NONE, True, None)

    # 5. Ajuste manual.
    if manual_rules:
        _apply_manual_rules(results, manual_rules)
    return [results[p.pdf_page] for p in pages]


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
