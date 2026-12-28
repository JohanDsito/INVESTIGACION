"""Versión en inglés de una consulta, con el glosario (CLAUDE.md §19, tarea 2).

Reglas aprobadas (27 dic. 2026):
- gana el término más largo del glosario, sin distinguir tildes ni mayúsculas; un término
  también se reconoce en plural ("-s" / "-es"), como en los sinónimos, pero antes va el término
  tal cual;
- si un término en español tiene varias traducciones, se usa la confirmada; entre iguales, la
  primera (la de número menor, el orden del vocabulario inicial);
- los términos propuestos también traducen: ``Translation.proposed`` los da para marcarlos como
  «traducción propuesta, por revisar»;
- lo que no está en el glosario **no pasa a la versión en inglés** (en ERIC, que exige todas las
  palabras, vaciaría la búsqueda), y el aviso dice qué se quitó. Excepción: nombres propios y
  siglas, que se dejan igual: una palabra con mayúscula que no esté al comienzo de la consulta, o
  una sigla (dos letras o más, todas en mayúsculas) en cualquier lugar. La mayúscula de la primera
  palabra no cuenta (ajuste del 28 dic. 2026: «Gestión escolar» no pasa «Gestión»); por eso el
  vocabulario inicial trae los nombres propios frecuentes («Colombia» → «Colombia»). El glosario
  se mira antes: «Calidad» al comienzo de la consulta se traduce;
- las palabras vacías («de», «la», «en»…) se quitan sin aviso, y los números se dejan igual;
- se conservan las frases entre comillas y las exclusiones. Una frase que no está completa en el
  glosario se busca sin comillas; una frase excluida incompleta no se excluye (excluir solo una
  parte quitaría más de lo pedido). Los dos casos llevan aviso.

Sin red ni base: el glosario llega como lista (:func:`api.glossary.active_entries`).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

from api.glossary import norm_term

OPEN_QUOTES = '"“«'
CLOSE_QUOTES = '"”»'
_QUOTE_CHARS = re.compile(r"[\"“”«»]")
_EDGE_PUNCT = re.compile(r"^[^\w]+|[^\w]+$")

FUNCTION_WORDS = frozenset(
    norm_term(w)
    for w in (
        "de del la las el los lo un una unos unas y e o u ni pero que "
        "en a al con por para sin sobre entre desde hacia hasta ante bajo tras según durante mediante "
        "su sus se como más muy este esta estos estas ese esa esos esas cual cuales donde"
    ).split()
)


@dataclass(frozen=True)
class GlossaryEntry:
    id: int
    term_es: str
    term_en: str
    status: str  # "proposed" | "confirmed"


@dataclass(frozen=True)
class UsedTerm:
    written: str  # tal como se escribió en la consulta
    term_es: str
    term_en: str
    status: str
    entry_id: int
    excluded: bool = False  # salió de una exclusión («-docente»)


@dataclass(frozen=True)
class Translation:
    source: str
    query: str  # versión en inglés; vacía si no hay nada que buscar
    used: tuple[UsedTerm, ...] = ()
    kept: tuple[str, ...] = ()  # nombres propios y siglas que se dejaron igual
    dropped: tuple[str, ...] = ()  # palabras que no están en el glosario, tal como se escribieron
    notices: tuple[str, ...] = ()
    has_positive: bool = False  # algo que buscar (no solo exclusiones)

    @property
    def proposed(self) -> tuple[UsedTerm, ...]:
        return tuple(u for u in self.used if u.status != "confirmed")

    @property
    def is_empty(self) -> bool:
        return not self.has_positive

    @property
    def translates_something(self) -> bool:
        """Algún término del glosario cambió al pasar a inglés. Si no (p. ej., «Colombia gestión» →
        «Colombia»), la versión en inglés solo repetiría nombres propios y traería cualquier cosa."""
        return any(norm_term(u.term_en) != norm_term(u.term_es) for u in self.used if not u.excluded)

    @property
    def same_as_source(self) -> bool:
        """La versión en inglés es la misma consulta (p. ej., solo nombres propios)."""
        return norm_term(self.query) == norm_term(self.source)


@dataclass
class _Token:
    written: str
    norm: str
    at_start: bool = False  # primera palabra de la consulta: su mayúscula no dice nada


# --- Glosario ---------------------------------------------------------------------------------


def _index(entries: list[GlossaryEntry]) -> dict[tuple[str, ...], GlossaryEntry]:
    """Por término en español (normalizado): la traducción confirmada o, entre iguales, la primera."""
    best: dict[tuple[str, ...], GlossaryEntry] = {}
    for e in entries:
        key = tuple(norm_term(e.term_es).split())
        if not key:
            continue
        current = best.get(key)
        rank = (e.status != "confirmed", e.id)
        if current is None or rank < (current.status != "confirmed", current.id):
            best[key] = e
    return best


def _same_or_plural(word: str, term_word: str) -> bool:
    """Igual que en los sinónimos: ``word`` es ``term_word`` o su plural en "-s" / "-es"."""
    return word == term_word or word == term_word + "s" or word == term_word + "es"


def _match(tokens: list[_Token], i: int, index: dict, by_length: dict) -> tuple[int, GlossaryEntry] | None:
    for length in range(min(max(by_length, default=0), len(tokens) - i), 0, -1):
        words = tuple(t.norm for t in tokens[i : i + length])
        exact = index.get(words)
        if exact is not None:
            return length, exact
        plural = [
            index[key]
            for key in by_length.get(length, ())
            if all(_same_or_plural(w, k) for w, k in zip(words, key))
        ]
        if plural:
            return length, min(plural, key=lambda e: (e.status != "confirmed", e.id))
    return None


# --- Consulta ---------------------------------------------------------------------------------


def _segments(text: str) -> list[tuple[bool, bool, str]]:
    """(excluida, es frase, texto) en el orden escrito; misma sintaxis que el buscador."""
    out: list[tuple[bool, bool, str]] = []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch.isspace():
            i += 1
            continue
        excluded = False
        if ch == "-" and (i == 0 or text[i - 1].isspace()):
            if i + 1 >= n or text[i + 1].isspace():
                i += 1
                continue
            excluded, i = True, i + 1
            ch = text[i]
        if ch in OPEN_QUOTES:
            end = next((j for j in range(i + 1, n) if text[j] in CLOSE_QUOTES), n)
            if text[i + 1 : end].strip():
                out.append((excluded, True, " ".join(text[i + 1 : end].split())))
            i = end + 1
            continue
        j = i
        while j < n and not text[j].isspace() and text[j] not in OPEN_QUOTES:
            j += 1
        out.append((excluded, False, text[i:j]))
        i = j
    return out


def _tokens(text: str) -> list[_Token]:
    tokens = []
    for raw in text.split():
        word = _EDGE_PUNCT.sub("", raw)
        if word:
            tokens.append(_Token(word, norm_term(word)))
    return tokens


def _clean_en(term: str) -> str:
    return " ".join(_QUOTE_CHARS.sub(" ", term).split())


def _items(tokens: list[_Token], index: dict, by_length: dict) -> list[tuple[str, object]]:
    """Cada parte: ("term", UsedTerm), ("keep", palabra), ("number", palabra), ("drop", palabra)."""
    items: list[tuple[str, object]] = []
    i = 0
    while i < len(tokens):
        found = _match(tokens, i, index, by_length)
        if found is not None:
            length, e = found
            written = " ".join(t.written for t in tokens[i : i + length])
            items.append(("term", UsedTerm(written, e.term_es, _clean_en(e.term_en), e.status, e.id)))
            i += length
            continue
        token = tokens[i]
        i += 1
        if token.norm in FUNCTION_WORDS:
            continue
        if not any(c.isalpha() for c in token.written):
            items.append(("number", token.written))
        elif _is_acronym(token.written) or (token.written[0].isupper() and not token.at_start):
            items.append(("keep", token.written))
        else:
            items.append(("drop", token.written))
    return items


def _is_acronym(word: str) -> bool:
    letters = [c for c in word if c.isalpha()]
    return len(letters) >= 2 and all(c.isupper() for c in letters)


def _join_names(names: list[str]) -> str:
    quoted = [f"«{n}»" for n in names]
    return quoted[0] if len(quoted) == 1 else ", ".join(quoted[:-1]) + " y " + quoted[-1]


def translate(text: str, entries: list[GlossaryEntry]) -> Translation:
    index = _index(entries)
    by_length: dict[int, list[tuple[str, ...]]] = {}
    for key in index:
        by_length.setdefault(len(key), []).append(key)

    pieces: list[str] = []
    used: list[UsedTerm] = []
    kept: list[str] = []
    dropped: list[str] = []
    phrase_notices: list[str] = []
    has_positive = False
    spanish_positive = False

    def emitted(items, excluded=False):
        """Las partes que pasan a inglés; anota lo usado y lo que se dejó igual."""
        out = []
        for kind, value in items:
            if kind == "term":
                used.append(replace(value, excluded=True) if excluded else value)
                out.append(value.term_en)
            elif kind in ("keep", "number"):
                if kind == "keep":
                    kept.append(value)
                out.append(value)
        return out

    def note_dropped(items):
        dropped.extend(v for k, v in items if k == "drop")

    segments = _segments(text)
    first_seen = False

    def tokens_of(segment_text: str) -> list[_Token]:
        nonlocal first_seen
        tokens = _tokens(segment_text)
        if tokens and not first_seen:
            tokens[0].at_start = True
            first_seen = True
        return tokens
    run: list[_Token] = []  # palabras sueltas seguidas: un término puede abarcar varias

    def flush_run():
        nonlocal has_positive
        if not run:
            return
        items = _items(run, index, by_length)
        note_dropped(items)
        out = emitted(items)
        if out:
            has_positive = True
            pieces.extend(out)
        run.clear()

    for excluded, is_phrase, seg in segments:
        if not excluded and not is_phrase:
            run.extend(tokens_of(seg))
            spanish_positive = True
            continue
        flush_run()
        tokens = tokens_of(seg)
        if not tokens:
            continue
        items = _items(tokens, index, by_length)
        complete = all(k != "drop" for k, _ in items)
        if not excluded:
            spanish_positive = True
            note_dropped(items)
            out = emitted(items)
            if not out:
                continue
            has_positive = True
            if is_phrase and complete:
                pieces.append('"' + " ".join(out) + '"')
            else:
                pieces.extend(out)
                if is_phrase:
                    phrase_notices.append(
                        f"La frase «{seg}» se buscó en inglés sin comillas: no está completa en el glosario."
                    )
            continue
        # Exclusión: solo si se puede traducir entera.
        note_dropped(items)
        if not complete:
            if is_phrase:
                phrase_notices.append(
                    f"La frase «{seg}» no se excluyó en la búsqueda en inglés: no está completa en el glosario."
                )
            continue
        out = emitted(items, excluded=True)
        if not out:
            continue
        joined = " ".join(out)
        pieces.append(f'-"{joined}"' if is_phrase or " " in joined else f"-{joined}")
    flush_run()

    dropped_unique = _unique(dropped)
    kept_unique = _unique(kept)
    notices: list[str] = []
    if dropped_unique:
        if len(dropped_unique) == 1:
            notices.append(
                f"No se incluyó {_join_names(dropped_unique)} en la búsqueda en inglés: no está en el glosario."
            )
        else:
            notices.append(
                f"No se incluyeron {_join_names(dropped_unique)} en la búsqueda en inglés: "
                "no están en el glosario."
            )
    if kept_unique:
        if len(kept_unique) == 1:
            notices.append(
                f"Se dejó igual en la búsqueda en inglés: {_join_names(kept_unique)} (nombre propio o sigla)."
            )
        else:
            notices.append(
                f"Se dejaron igual en la búsqueda en inglés: {_join_names(kept_unique)} "
                "(nombres propios o siglas)."
            )
    notices.extend(phrase_notices)
    if not has_positive and spanish_positive:
        notices.append("No se hizo la búsqueda en inglés: ninguna palabra de la consulta está en el glosario.")

    return Translation(
        source=" ".join(text.split()),
        query=" ".join(pieces),
        used=tuple(used),
        kept=tuple(kept_unique),
        dropped=tuple(dropped_unique),
        notices=tuple(notices),
        has_positive=has_positive,
    )


def _unique(words: list[str]) -> list[str]:
    seen: set[str] = set()
    out = []
    for w in words:
        key = norm_term(w)
        if key not in seen:
            seen.add(key)
            out.append(w)
    return out
