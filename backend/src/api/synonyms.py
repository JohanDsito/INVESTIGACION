"""Sinónimos históricos: mantenimiento desde la pestaña «Vocabulario» (CLAUDE.md §19, tarea 4).

Un grupo reúne los nombres que tuvo una misma idea en distintas épocas (migración 0005); la búsqueda en la
biblioteca los usa (:mod:`api.search.synonyms`). La lista es del investigador (material del cliente):
nada de esto se escribe en el repositorio.

- Grupos: añadir (con sus primeros términos), cambiar nombre o nota, borrar.
- Términos: añadir, editar (término, época, nota), confirmar y borrar. Lo que el investigador agrega o
  edita queda confirmado; «propuesto» queda para sinónimos que sugiera el sistema más adelante.
- **Borrar es marcar** (0019, decisión del 28 dic. 2026): ``deleted_at`` y quién. Son decisiones
  metodológicas que cambian los resultados de la búsqueda: deben poder reconstruirse. La búsqueda ignora
  un término borrado y todos los términos de un grupo borrado. Agregar de nuevo un grupo o un término
  borrado lo recupera (acción ``synonym_restored``); al recuperar un grupo vuelven sus términos, salvo los
  que se habían borrado uno por uno.
- Cada cambio va al registro de acciones (``synonym_added`` / ``_edited`` / ``_confirmed`` /
  ``_deleted`` / ``_restored``) con quién, los números y los nombres de los campos cambiados, sin los
  valores.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Iterable, Mapping, Protocol

import psycopg

from api.auth.accounts import record
from api.glossary import norm_term

MAX_TEXT = 200
MAX_NOTE = 2000
GROUP_FIELDS = ("label", "note")
TERM_FIELDS = ("term", "period", "note")


class SynonymError(Exception):
    """Dato o acción no válidos; el mensaje, en español, dice por qué."""


class SynonymNotFound(SynonymError):
    """El grupo o el término no existe (o está borrado)."""


class _Actor(Protocol):
    user_id: int
    username: str


@dataclass(frozen=True)
class Term:
    id: int
    group_id: int
    term: str
    period: str | None
    note: str | None
    status: str
    created_at: datetime
    deleted_at: datetime | None = None
    deleted_username: str | None = None


@dataclass(frozen=True)
class Group:
    id: int
    label: str
    note: str | None
    terms: tuple[Term, ...]
    created_at: datetime
    updated_at: datetime
    deleted_at: datetime | None = None
    deleted_username: str | None = None


def _text(value: Any, what: str) -> str:
    text = " ".join(str(value or "").split())
    if not norm_term(text):
        raise SynonymError(f"El {what} está vacío.")
    if len(text) > MAX_TEXT:
        raise SynonymError(f"El {what} pasa de {MAX_TEXT} caracteres.")
    return text


def _optional(value: Any, what: str, limit: int) -> str | None:
    text = " ".join(str(value or "").split())
    if len(text) > limit:
        raise SynonymError(f"{what} pasa de {limit} caracteres.")
    return text or None


_TERM_COLUMNS = "id, group_id, term, period, note, status, created_at, deleted_at, deleted_username"
_GROUP_COLUMNS = "id, label, note, created_at, updated_at, deleted_at, deleted_username"


def _make_group(row: tuple, terms: Iterable[Term]) -> Group:
    return Group(row[0], row[1], row[2], tuple(terms), row[3], row[4], row[5], row[6])


def list_groups(conn: psycopg.Connection, *, include_deleted: bool = False) -> list[Group]:
    """Grupos con sus términos; sin ``include_deleted``, solo lo que usa la búsqueda."""
    terms: dict[int, list[Term]] = {}
    for row in conn.execute(f"SELECT {_TERM_COLUMNS} FROM synonym_terms ORDER BY group_id, id"):
        term = Term(*row)
        if include_deleted or term.deleted_at is None:
            terms.setdefault(term.group_id, []).append(term)
    where = "" if include_deleted else "WHERE deleted_at IS NULL"
    rows = conn.execute(f"SELECT {_GROUP_COLUMNS} FROM synonym_groups {where} ORDER BY f_norm_term(label), id")
    return [_make_group(r, terms.get(r[0], ())) for r in rows]


def _group(conn: psycopg.Connection, group_id: int, *, deleted_ok: bool = False) -> Group:
    row = conn.execute(f"SELECT {_GROUP_COLUMNS} FROM synonym_groups WHERE id = %s FOR UPDATE", (group_id,)).fetchone()
    if row is None or (row[5] is not None and not deleted_ok):
        raise SynonymNotFound(f"No existe el grupo {group_id} de sinónimos (o está borrado).")
    terms = conn.execute(
        f"SELECT {_TERM_COLUMNS} FROM synonym_terms WHERE group_id = %s AND deleted_at IS NULL ORDER BY id", (group_id,)
    )
    return _make_group(row, (Term(*t) for t in terms))


def _term(conn: psycopg.Connection, term_id: int) -> Term:
    row = conn.execute(
        f"SELECT {', '.join('t.' + c for c in _TERM_COLUMNS.split(', '))} FROM synonym_terms t "
        "JOIN synonym_groups g ON g.id = t.group_id "
        "WHERE t.id = %s AND t.deleted_at IS NULL AND g.deleted_at IS NULL FOR UPDATE OF t",
        (term_id,),
    ).fetchone()
    if row is None:
        raise SynonymNotFound(f"No existe el término {term_id} de sinónimos (o está borrado).")
    return Term(*row)


def _same_label(conn: psycopg.Connection, label: str) -> tuple[int, bool] | None:
    """(número, borrado) del grupo con ese nombre, sin tildes ni mayúsculas."""
    row = conn.execute(
        "SELECT id, deleted_at IS NOT NULL FROM synonym_groups WHERE f_norm_term(label) = f_norm_term(%s)", (label,)
    ).fetchone()
    return (row[0], row[1]) if row else None


def _same_term(conn: psycopg.Connection, group_id: int, term: str) -> tuple[int, bool] | None:
    row = conn.execute(
        "SELECT id, deleted_at IS NOT NULL FROM synonym_terms WHERE group_id = %s AND f_norm_term(term) = f_norm_term(%s)",
        (group_id, term),
    ).fetchone()
    return (row[0], row[1]) if row else None


def _upsert_term(conn: psycopg.Connection, group_id: int, item: Mapping[str, Any]) -> tuple[int, bool]:
    """Agrega el término al grupo o, si estaba borrado, lo recupera. (número, recuperado)."""
    term = _text(item.get("term"), "término")
    period = _optional(item.get("period"), "La época", MAX_TEXT)
    note = _optional(item.get("note"), "La nota", MAX_NOTE)
    existing = _same_term(conn, group_id, term)
    if existing is not None and not existing[1]:
        raise SynonymError(f"El término «{term}» ya está en este grupo.")
    if existing is not None:
        conn.execute(
            "UPDATE synonym_terms SET term = %s, period = COALESCE(%s, period), note = COALESCE(%s, note), "
            "status = 'confirmed', deleted_at = NULL, deleted_by = NULL, deleted_username = NULL WHERE id = %s",
            (term, period, note, existing[0]),
        )
        return existing[0], True
    term_id = conn.execute(
        "INSERT INTO synonym_terms (group_id, term, period, note, status) VALUES (%s, %s, %s, %s, 'confirmed') "
        "RETURNING id",
        (group_id, term, period, note),
    ).fetchone()[0]
    return term_id, False


def add_group(
    conn: psycopg.Connection, actor: _Actor, label: Any, note: Any = None,
    terms: Iterable[Mapping[str, Any]] = (), *, origin: str = "api",
) -> Group:  # fmt: skip
    """Crea el grupo o, si había uno borrado con ese nombre, lo recupera (con sus términos)."""
    clean = _text(label, "nombre del grupo")
    clean_note = _optional(note, "La nota", MAX_NOTE)
    existing = _same_label(conn, clean)
    if existing is not None and not existing[1]:
        raise SynonymError(f"Ya existe un grupo llamado «{clean}».")
    if existing is not None:
        group_id = existing[0]
        conn.execute(
            "UPDATE synonym_groups SET label = %s, note = COALESCE(%s, note), deleted_at = NULL, deleted_by = NULL, "
            "deleted_username = NULL WHERE id = %s",
            (clean, clean_note, group_id),
        )
        action = "synonym_restored"
    else:
        group_id = conn.execute(
            "INSERT INTO synonym_groups (label, note) VALUES (%s, %s) RETURNING id", (clean, clean_note)
        ).fetchone()[0]
        action = "synonym_added"
    term_ids = [_upsert_term(conn, group_id, item)[0] for item in terms]
    record(conn, action, actor.username, user_id=actor.user_id, origin=origin,
           detail={"group_id": group_id, "term_ids": term_ids})  # fmt: skip
    return _group(conn, group_id)


def edit_group(
    conn: psycopg.Connection, actor: _Actor, group_id: int, changes: Mapping[str, Any], *, origin: str = "api"
) -> Group:
    unknown = [k for k in changes if k not in GROUP_FIELDS]
    if unknown:
        raise SynonymError(f"El campo «{unknown[0]}» no se puede cambiar (solo nombre y nota del grupo).")
    current = _group(conn, group_id)
    new = {
        "label": _text(changes["label"], "nombre del grupo") if "label" in changes else current.label,
        "note": _optional(changes["note"], "La nota", MAX_NOTE) if "note" in changes else current.note,
    }
    fields = [k for k in GROUP_FIELDS if new[k] != getattr(current, k)]
    if not fields:
        raise SynonymError("No hay cambios que guardar.")
    other = _same_label(conn, new["label"])
    if other is not None and other[0] != group_id:
        if other[1]:
            raise SynonymError(
                f"Hay un grupo borrado llamado «{new['label']}»: agrégalo de nuevo para recuperarlo, o usa otro nombre."
            )
        raise SynonymError(f"Ya existe un grupo llamado «{new['label']}».")
    conn.execute("UPDATE synonym_groups SET label = %s, note = %s WHERE id = %s", (new["label"], new["note"], group_id))
    record(conn, "synonym_edited", actor.username, user_id=actor.user_id, origin=origin,
           detail={"group_id": group_id, "fields": fields})  # fmt: skip
    return _group(conn, group_id)


def delete_group(conn: psycopg.Connection, actor: _Actor, group_id: int, *, origin: str = "api") -> Group:
    current = _group(conn, group_id)
    conn.execute(
        "UPDATE synonym_groups SET deleted_at = now(), deleted_by = %s, deleted_username = %s WHERE id = %s",
        (actor.user_id, actor.username, group_id),
    )
    record(conn, "synonym_deleted", actor.username, user_id=actor.user_id, origin=origin,
           detail={"group_id": group_id, "terms": len(current.terms)})  # fmt: skip
    return _group(conn, group_id, deleted_ok=True)


def add_term(
    conn: psycopg.Connection, actor: _Actor, group_id: int, term: Any, *, period: Any = None, note: Any = None,
    origin: str = "api",
) -> Term:  # fmt: skip
    """Agrega el término al grupo o, si estaba borrado en ese grupo, lo recupera."""
    _group(conn, group_id)
    term_id, restored = _upsert_term(conn, group_id, {"term": term, "period": period, "note": note})
    record(conn, "synonym_restored" if restored else "synonym_added", actor.username, user_id=actor.user_id,
           origin=origin, detail={"group_id": group_id, "term_ids": [term_id]})  # fmt: skip
    return _term(conn, term_id)


def edit_term(
    conn: psycopg.Connection, actor: _Actor, term_id: int, changes: Mapping[str, Any], *, origin: str = "api"
) -> Term:
    unknown = [k for k in changes if k not in TERM_FIELDS]
    if unknown:
        raise SynonymError(f"El campo «{unknown[0]}» no se puede cambiar (solo término, época y nota).")
    current = _term(conn, term_id)
    new = {
        "term": _text(changes["term"], "término") if "term" in changes else current.term,
        "period": _optional(changes["period"], "La época", MAX_TEXT) if "period" in changes else current.period,
        "note": _optional(changes["note"], "La nota", MAX_NOTE) if "note" in changes else current.note,
    }
    fields = [k for k in TERM_FIELDS if new[k] != getattr(current, k)]
    if not fields:
        raise SynonymError("No hay cambios que guardar.")
    other = _same_term(conn, current.group_id, new["term"])
    if other is not None and other[0] != term_id:
        if other[1]:
            raise SynonymError(
                f"El término «{new['term']}» está borrado en este grupo: agrégalo de nuevo para recuperarlo."
            )
        raise SynonymError(f"El término «{new['term']}» ya está en este grupo.")
    conn.execute(
        "UPDATE synonym_terms SET term = %s, period = %s, note = %s, status = 'confirmed' WHERE id = %s",
        (new["term"], new["period"], new["note"], term_id),
    )
    record(conn, "synonym_edited", actor.username, user_id=actor.user_id, origin=origin,
           detail={"group_id": current.group_id, "term_id": term_id, "fields": fields})  # fmt: skip
    return _term(conn, term_id)


def confirm_term(conn: psycopg.Connection, actor: _Actor, term_id: int, *, origin: str = "api") -> Term:
    current = _term(conn, term_id)
    if current.status == "confirmed":
        raise SynonymError(f"El término «{current.term}» ya está confirmado.")
    conn.execute("UPDATE synonym_terms SET status = 'confirmed' WHERE id = %s", (term_id,))
    record(conn, "synonym_confirmed", actor.username, user_id=actor.user_id, origin=origin,
           detail={"group_id": current.group_id, "term_id": term_id})  # fmt: skip
    return _term(conn, term_id)


def delete_term(conn: psycopg.Connection, actor: _Actor, term_id: int, *, origin: str = "api") -> None:
    current = _term(conn, term_id)
    conn.execute(
        "UPDATE synonym_terms SET deleted_at = now(), deleted_by = %s, deleted_username = %s WHERE id = %s",
        (actor.user_id, actor.username, term_id),
    )
    record(conn, "synonym_deleted", actor.username, user_id=actor.user_id, origin=origin,
           detail={"group_id": current.group_id, "term_id": term_id})  # fmt: skip
