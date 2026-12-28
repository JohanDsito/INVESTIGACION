"""Glosario español–inglés: vocabulario inicial (CLAUDE.md §19, tarea 1).

- ``db/seeds/glosario_es_en.tsv``: vocabulario general de investigación educativa que escribió Claude
  (no es material del cliente). Columnas separadas por tabulador: español, inglés y nota opcional.
- ``read_seed`` lo lee y lo comprueba antes de conectar a la base: una línea mala no toca nada.
- ``load_seed`` agrega solo los pares que faltan, como «propuesto, por revisar» (``origin = 'seed'``).
  Nunca toca lo confirmado, editado o borrado: cada entrada del archivo guarda su par original
  (``seed_key``), que no cambia aunque el investigador la edite, y un par que él agregó a mano tampoco
  se vuelve a proponer (índice único del par).

Mantenimiento desde la pestaña «Vocabulario» (tarea 4): ``list_entries``, ``add_entry``, ``edit_entry``,
``confirm_entry`` y ``delete_entry``, cada una con quién (``actor``: ``user_id`` y ``username``) y su
acción en el registro (``glossary_added`` / ``_edited`` / ``_confirmed`` / ``_deleted``). El registro
guarda el número de la entrada y los nombres de los campos cambiados, sin los valores.
- Lo que el investigador agrega o edita queda **confirmado** a su nombre (lo escribió él o ella); solo el
  vocabulario inicial entra «propuesto».
- Borrar marca la entrada (``deleted_at`` y quién, 0019): deja de traducir y el vocabulario inicial no la
  vuelve a proponer. Agregar de nuevo un par borrado lo recupera, con la acción ``glossary_restored``.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping, Protocol

from typing import TYPE_CHECKING

import psycopg

from api.auth.accounts import record

if TYPE_CHECKING:
    from api.sources.translate import GlossaryEntry

SEED_FILE = Path("db") / "seeds" / "glosario_es_en.tsv"
MAX_TERM = 200
MAX_NOTE = 2000
EDITABLE = ("term_es", "term_en", "note")
_HEADER = ("español", "inglés")


class GlossaryError(Exception):
    """Archivo o dato del glosario que no se puede usar; el mensaje, en español, dice por qué."""


class GlossaryNotFound(GlossaryError):
    """La entrada no existe (o está borrada)."""


class _Actor(Protocol):
    user_id: int
    username: str


@dataclass(frozen=True)
class Entry:
    id: int
    term_es: str
    term_en: str
    note: str | None
    status: str
    origin: str
    confirmed_at: datetime | None
    confirmed_username: str | None
    edited_at: datetime | None
    deleted_at: datetime | None
    created_at: datetime
    deleted_username: str | None = None  # quién la borró (0019)


@dataclass(frozen=True)
class SeedEntry:
    term_es: str
    term_en: str
    note: str | None


@dataclass(frozen=True)
class SeedResult:
    added: int  # pares nuevos, como «propuesto»
    already: int  # pares que ya estaban (del archivo o agregados por el investigador)


def norm_term(text: str) -> str:
    """Igual que ``f_norm_term`` de la base: sin tildes, minúsculas y espacios simples."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return " ".join(plain.lower().split())


def seed_key(entry: SeedEntry) -> str:
    return f"{norm_term(entry.term_es)}|{norm_term(entry.term_en)}"


def read_seed(path: Path) -> list[SeedEntry]:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise GlossaryError(f"No se encontró el archivo del glosario: {path}") from None
    except UnicodeDecodeError:
        raise GlossaryError(f"El archivo del glosario no está en UTF-8: {path}") from None
    entries: list[SeedEntry] = []
    seen: dict[str, int] = {}
    for number, raw in enumerate(text.splitlines(), start=1):
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        cells = raw.split("\t")
        if tuple(c.strip().lower() for c in cells[:2]) == _HEADER:
            continue
        if not 2 <= len(cells) <= 3:
            raise GlossaryError(
                f"Línea {number}: se esperan 2 o 3 columnas separadas por tabulador (español, inglés y nota)."
            )
        es, en = (" ".join(c.split()) for c in cells[:2])
        note = " ".join(cells[2].split()) if len(cells) == 3 else ""
        if not es or not en:
            raise GlossaryError(f"Línea {number}: el término en español o en inglés está vacío.")
        if len(es) > MAX_TERM or len(en) > MAX_TERM:
            raise GlossaryError(f"Línea {number}: un término pasa de {MAX_TERM} caracteres.")
        entry = SeedEntry(es, en, note or None)
        key = seed_key(entry)
        if key in seen:
            raise GlossaryError(f"Línea {number}: el par «{es}» → «{en}» repite el de la línea {seen[key]}.")
        seen[key] = number
        entries.append(entry)
    return entries


def active_entries(conn: psycopg.Connection) -> list[GlossaryEntry]:
    """El glosario que traduce: sin las entradas borradas, por número (el orden del archivo inicial)."""
    from api.sources.translate import GlossaryEntry

    rows = conn.execute(
        "SELECT id, term_es, term_en, status FROM glossary_terms WHERE deleted_at IS NULL ORDER BY id"
    ).fetchall()
    return [GlossaryEntry(*row) for row in rows]


def load_seed(conn: psycopg.Connection, entries: list[SeedEntry]) -> SeedResult:
    added = 0
    for entry in entries:
        cursor = conn.execute(
            "INSERT INTO glossary_terms (term_es, term_en, note, status, origin, seed_key) "
            "VALUES (%s, %s, %s, 'proposed', 'seed', %s) ON CONFLICT DO NOTHING",
            (entry.term_es, entry.term_en, entry.note, seed_key(entry)),
        )
        added += cursor.rowcount
    return SeedResult(added=added, already=len(entries) - added)


# --- Mantenimiento (tarea 4) ------------------------------------------------------------------------

_COLUMNS = (
    "id, term_es, term_en, note, status, origin, confirmed_at, confirmed_username, edited_at, deleted_at, created_at, "
    "deleted_username"
)


def _clean_term(value: Any, label: str) -> str:
    text = " ".join(str(value or "").split())
    if not norm_term(text):
        raise GlossaryError(f"El término {label} está vacío.")
    if len(text) > MAX_TERM:
        raise GlossaryError(f"El término {label} pasa de {MAX_TERM} caracteres.")
    return text


def _clean_note(value: Any) -> str | None:
    text = " ".join(str(value or "").split())
    if len(text) > MAX_NOTE:
        raise GlossaryError(f"La nota pasa de {MAX_NOTE} caracteres.")
    return text or None


def list_entries(conn: psycopg.Connection, *, include_deleted: bool = False) -> list[Entry]:
    where = "" if include_deleted else "WHERE deleted_at IS NULL"
    rows = conn.execute(f"SELECT {_COLUMNS} FROM glossary_terms {where} ORDER BY id").fetchall()
    return [Entry(*row) for row in rows]


def _get(conn: psycopg.Connection, entry_id: int, *, lock: bool = True, deleted_ok: bool = False) -> Entry:
    row = conn.execute(
        f"SELECT {_COLUMNS} FROM glossary_terms WHERE id = %s{' FOR UPDATE' if lock else ''}", (entry_id,)
    ).fetchone()
    if row is None or (row[9] is not None and not deleted_ok):
        raise GlossaryNotFound(f"No existe la entrada {entry_id} del glosario (o está borrada).")
    return Entry(*row)


def _same_pair(conn: psycopg.Connection, term_es: str, term_en: str) -> tuple[int, bool] | None:
    """(número, borrada) de la entrada con el mismo par, sin tildes ni mayúsculas."""
    row = conn.execute(
        "SELECT id, deleted_at IS NOT NULL FROM glossary_terms "
        "WHERE f_norm_term(term_es) = f_norm_term(%s) AND f_norm_term(term_en) = f_norm_term(%s)",
        (term_es, term_en),
    ).fetchone()
    return (row[0], row[1]) if row else None


def _duplicate(term_es: str, term_en: str) -> GlossaryError:
    return GlossaryError(f"El par «{term_es}» → «{term_en}» ya está en el glosario.")


def add_entry(
    conn: psycopg.Connection, actor: _Actor, term_es: Any, term_en: Any, note: Any = None, *, origin: str = "api"
) -> Entry:
    es, en, clean_note = _clean_term(term_es, "en español"), _clean_term(term_en, "en inglés"), _clean_note(note)
    existing = _same_pair(conn, es, en)
    if existing is not None and not existing[1]:
        raise _duplicate(es, en)
    if existing is not None:  # estaba borrada: se recupera
        entry_id = existing[0]
        conn.execute(
            "UPDATE glossary_terms SET term_es = %s, term_en = %s, note = %s, deleted_at = NULL, deleted_by = NULL, "
            "deleted_username = NULL, edited_at = now(), status = 'confirmed', confirmed_at = now(), "
            "confirmed_by = %s, confirmed_username = %s WHERE id = %s",
            (es, en, clean_note, actor.user_id, actor.username, entry_id),
        )
        record(conn, "glossary_restored", actor.username, user_id=actor.user_id, origin=origin,
               detail={"id": entry_id})  # fmt: skip
        return _get(conn, entry_id, lock=False)
    entry_id = conn.execute(
        "INSERT INTO glossary_terms (term_es, term_en, note, status, origin, confirmed_at, confirmed_by, "
        "confirmed_username) VALUES (%s, %s, %s, 'confirmed', 'user', now(), %s, %s) RETURNING id",
        (es, en, clean_note, actor.user_id, actor.username),
    ).fetchone()[0]
    record(conn, "glossary_added", actor.username, user_id=actor.user_id, origin=origin, detail={"id": entry_id})
    return _get(conn, entry_id, lock=False)


def edit_entry(
    conn: psycopg.Connection, actor: _Actor, entry_id: int, changes: Mapping[str, Any], *, origin: str = "api"
) -> Entry:
    unknown = [k for k in changes if k not in EDITABLE]
    if unknown:
        raise GlossaryError(f"El campo «{unknown[0]}» no se puede cambiar (solo término en español, en inglés y nota).")
    current = _get(conn, entry_id)
    new = {
        "term_es": _clean_term(changes["term_es"], "en español") if "term_es" in changes else current.term_es,
        "term_en": _clean_term(changes["term_en"], "en inglés") if "term_en" in changes else current.term_en,
        "note": _clean_note(changes["note"]) if "note" in changes else current.note,
    }
    fields = [k for k in EDITABLE if new[k] != getattr(current, k)]
    if not fields:
        raise GlossaryError("No hay cambios que guardar.")
    other = _same_pair(conn, new["term_es"], new["term_en"])
    if other is not None and other[0] != entry_id:
        raise _duplicate(new["term_es"], new["term_en"])
    conn.execute(
        "UPDATE glossary_terms SET term_es = %s, term_en = %s, note = %s, edited_at = now(), status = 'confirmed', "
        "confirmed_at = COALESCE(confirmed_at, now()), confirmed_by = COALESCE(confirmed_by, %s), "
        "confirmed_username = COALESCE(confirmed_username, %s) WHERE id = %s",
        (new["term_es"], new["term_en"], new["note"], actor.user_id, actor.username, entry_id),
    )
    record(conn, "glossary_edited", actor.username, user_id=actor.user_id, origin=origin,
           detail={"id": entry_id, "fields": fields})  # fmt: skip
    return _get(conn, entry_id, lock=False)


def confirm_entry(conn: psycopg.Connection, actor: _Actor, entry_id: int, *, origin: str = "api") -> Entry:
    current = _get(conn, entry_id)
    if current.status == "confirmed":
        raise GlossaryError(f"La entrada «{current.term_es}» → «{current.term_en}» ya está confirmada.")
    conn.execute(
        "UPDATE glossary_terms SET status = 'confirmed', confirmed_at = now(), confirmed_by = %s, "
        "confirmed_username = %s WHERE id = %s",
        (actor.user_id, actor.username, entry_id),
    )
    record(conn, "glossary_confirmed", actor.username, user_id=actor.user_id, origin=origin, detail={"id": entry_id})
    return _get(conn, entry_id, lock=False)


def delete_entry(conn: psycopg.Connection, actor: _Actor, entry_id: int, *, origin: str = "api") -> Entry:
    _get(conn, entry_id)
    conn.execute(
        "UPDATE glossary_terms SET deleted_at = now(), deleted_by = %s, deleted_username = %s WHERE id = %s",
        (actor.user_id, actor.username, entry_id),
    )
    record(conn, "glossary_deleted", actor.username, user_id=actor.user_id, origin=origin, detail={"id": entry_id})
    return _get(conn, entry_id, lock=False, deleted_ok=True)
