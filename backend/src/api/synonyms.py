"""Sinónimos históricos: mantenimiento desde la pestaña «Vocabulario» (CLAUDE.md §19, tarea 4).

Un grupo reúne los nombres que tuvo una misma idea en distintas épocas (migración 0005); la búsqueda en la
biblioteca los usa (:mod:`api.search.synonyms`). La lista es del investigador (material del cliente):
nada de esto se escribe en el repositorio.

- Grupos: añadir (con sus primeros términos), cambiar nombre o nota, borrar (con sus términos).
- Términos: añadir, editar (término, época, nota), confirmar y borrar. Lo que el investigador agrega o
  edita queda confirmado; «propuesto» queda para sinónimos que sugiera el sistema más adelante.
- Cada cambio va al registro de acciones (``synonym_added`` / ``_edited`` / ``_confirmed`` /
  ``_deleted``) con quién, los números y los nombres de los campos cambiados, sin los valores.
- Borrar un grupo o un término lo quita de la base (las tablas no tienen borrado marcado); la interfaz
  pide confirmarlo.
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
    """El grupo o el término no existe."""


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


@dataclass(frozen=True)
class Group:
    id: int
    label: str
    note: str | None
    terms: tuple[Term, ...]
    created_at: datetime
    updated_at: datetime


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


_TERM_COLUMNS = "id, group_id, term, period, note, status, created_at"


def list_groups(conn: psycopg.Connection) -> list[Group]:
    terms: dict[int, list[Term]] = {}
    for row in conn.execute(f"SELECT {_TERM_COLUMNS} FROM synonym_terms ORDER BY group_id, id"):
        terms.setdefault(row[1], []).append(Term(*row))
    rows = conn.execute(
        "SELECT id, label, note, created_at, updated_at FROM synonym_groups ORDER BY f_norm_term(label), id"
    ).fetchall()
    return [Group(r[0], r[1], r[2], tuple(terms.get(r[0], ())), r[3], r[4]) for r in rows]


def _group(conn: psycopg.Connection, group_id: int) -> Group:
    row = conn.execute(
        "SELECT id, label, note, created_at, updated_at FROM synonym_groups WHERE id = %s FOR UPDATE", (group_id,)
    ).fetchone()
    if row is None:
        raise SynonymNotFound(f"No existe el grupo {group_id} de sinónimos.")
    terms = conn.execute(f"SELECT {_TERM_COLUMNS} FROM synonym_terms WHERE group_id = %s ORDER BY id", (group_id,))
    return Group(row[0], row[1], row[2], tuple(Term(*t) for t in terms), row[3], row[4])


def _term(conn: psycopg.Connection, term_id: int) -> Term:
    row = conn.execute(f"SELECT {_TERM_COLUMNS} FROM synonym_terms WHERE id = %s FOR UPDATE", (term_id,)).fetchone()
    if row is None:
        raise SynonymNotFound(f"No existe el término {term_id} de sinónimos.")
    return Term(*row)


def _check_label_free(conn: psycopg.Connection, label: str, group_id: int | None = None) -> None:
    row = conn.execute(
        "SELECT id FROM synonym_groups WHERE f_norm_term(label) = f_norm_term(%s) AND id IS DISTINCT FROM %s",
        (label, group_id),
    ).fetchone()
    if row is not None:
        raise SynonymError(f"Ya existe un grupo llamado «{label}».")


def _check_term_free(conn: psycopg.Connection, group_id: int, term: str, term_id: int | None = None) -> None:
    row = conn.execute(
        "SELECT id FROM synonym_terms WHERE group_id = %s AND f_norm_term(term) = f_norm_term(%s) "
        "AND id IS DISTINCT FROM %s",
        (group_id, term, term_id),
    ).fetchone()
    if row is not None:
        raise SynonymError(f"El término «{term}» ya está en este grupo.")


def _insert_term(conn: psycopg.Connection, group_id: int, item: Mapping[str, Any]) -> int:
    term = _text(item.get("term"), "término")
    _check_term_free(conn, group_id, term)
    return conn.execute(
        "INSERT INTO synonym_terms (group_id, term, period, note, status) VALUES (%s, %s, %s, %s, 'confirmed') "
        "RETURNING id",
        (group_id, term, _optional(item.get("period"), "La época", MAX_TEXT),
         _optional(item.get("note"), "La nota", MAX_NOTE)),
    ).fetchone()[0]  # fmt: skip


def add_group(
    conn: psycopg.Connection, actor: _Actor, label: Any, note: Any = None,
    terms: Iterable[Mapping[str, Any]] = (), *, origin: str = "api",
) -> Group:  # fmt: skip
    clean = _text(label, "nombre del grupo")
    _check_label_free(conn, clean)
    group_id = conn.execute(
        "INSERT INTO synonym_groups (label, note) VALUES (%s, %s) RETURNING id",
        (clean, _optional(note, "La nota", MAX_NOTE)),
    ).fetchone()[0]
    term_ids = [_insert_term(conn, group_id, item) for item in terms]
    record(conn, "synonym_added", actor.username, user_id=actor.user_id, origin=origin,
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
    _check_label_free(conn, new["label"], group_id)
    conn.execute("UPDATE synonym_groups SET label = %s, note = %s WHERE id = %s", (new["label"], new["note"], group_id))
    record(conn, "synonym_edited", actor.username, user_id=actor.user_id, origin=origin,
           detail={"group_id": group_id, "fields": fields})  # fmt: skip
    return _group(conn, group_id)


def delete_group(conn: psycopg.Connection, actor: _Actor, group_id: int, *, origin: str = "api") -> None:
    current = _group(conn, group_id)
    conn.execute("DELETE FROM synonym_groups WHERE id = %s", (group_id,))  # sus términos, en cascada
    record(conn, "synonym_deleted", actor.username, user_id=actor.user_id, origin=origin,
           detail={"group_id": group_id, "terms": len(current.terms)})  # fmt: skip


def add_term(
    conn: psycopg.Connection, actor: _Actor, group_id: int, term: Any, *, period: Any = None, note: Any = None,
    origin: str = "api",
) -> Term:  # fmt: skip
    _group(conn, group_id)
    term_id = _insert_term(conn, group_id, {"term": term, "period": period, "note": note})
    record(conn, "synonym_added", actor.username, user_id=actor.user_id, origin=origin,
           detail={"group_id": group_id, "term_ids": [term_id]})  # fmt: skip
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
    _check_term_free(conn, current.group_id, new["term"], term_id)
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
    conn.execute("DELETE FROM synonym_terms WHERE id = %s", (term_id,))
    record(conn, "synonym_deleted", actor.username, user_id=actor.user_id, origin=origin,
           detail={"group_id": current.group_id, "term_id": term_id})  # fmt: skip
