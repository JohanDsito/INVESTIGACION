"""Rutas de la pestaña «Vocabulario»: glosario español–inglés y sinónimos históricos (CLAUDE.md §19, tarea 4).

Solo sesión web (el token del procesador recibe 403). La lógica está en :mod:`api.glossary` y
:mod:`api.synonyms`; aquí se traducen sus errores (400 dato o acción no válidos, 404 no existe) y se da
forma al JSON. Cada cambio queda en el registro de acciones con quién lo hizo.

Glosario: ``GET /glossary`` (``deleted=true`` incluye las borradas), ``POST /glossary``,
``PATCH /glossary/{id}``, ``POST /glossary/{id}/confirm`` y ``DELETE /glossary/{id}``.
Sinónimos: ``GET /synonyms`` (``deleted=true`` incluye los borrados), ``POST /synonyms`` (grupo con sus
primeros términos; si había uno borrado con ese nombre, lo recupera),
``PATCH /synonyms/{group_id}``, ``DELETE /synonyms/{group_id}``, ``POST /synonyms/{group_id}/terms``,
``PATCH /synonyms/terms/{term_id}``, ``POST /synonyms/terms/{term_id}/confirm`` y
``DELETE /synonyms/terms/{term_id}``.
"""

from __future__ import annotations

from typing import Annotated, Any

import psycopg
from fastapi import APIRouter, Body, Depends, HTTPException
from pydantic import BaseModel, Field

from api import glossary as gl
from api import synonyms as sy
from api.auth import Principal

from .auth import require_web
from .database import get_conn

router = APIRouter(dependencies=[Depends(require_web)])

# Topes del tamaño de la petición; los límites reales (con mensaje en español) los ponen los módulos.
Text = Annotated[str | None, Field(max_length=5 * gl.MAX_NOTE)]


def _http(exc: Exception) -> HTTPException:
    return HTTPException(404 if isinstance(exc, (gl.GlossaryNotFound, sy.SynonymNotFound)) else 400, str(exc))


def _iso(value) -> str | None:
    return value.isoformat() if value else None


def _entry(e: gl.Entry) -> dict:
    return {
        "id": e.id, "term_es": e.term_es, "term_en": e.term_en, "note": e.note, "status": e.status,
        "origin": e.origin, "confirmed_at": _iso(e.confirmed_at), "confirmed_by": e.confirmed_username,
        "edited_at": _iso(e.edited_at), "deleted_at": _iso(e.deleted_at), "deleted_by": e.deleted_username,
        "created_at": _iso(e.created_at),
    }  # fmt: skip


def _term(t: sy.Term) -> dict:
    return {"id": t.id, "group_id": t.group_id, "term": t.term, "period": t.period, "note": t.note,
            "status": t.status, "created_at": _iso(t.created_at), "deleted_at": _iso(t.deleted_at),
            "deleted_by": t.deleted_username}  # fmt: skip


def _group(g: sy.Group) -> dict:
    return {"id": g.id, "label": g.label, "note": g.note, "terms": [_term(t) for t in g.terms],
            "created_at": _iso(g.created_at), "updated_at": _iso(g.updated_at), "deleted_at": _iso(g.deleted_at),
            "deleted_by": g.deleted_username}  # fmt: skip


# --- Glosario -----------------------------------------------------------------------------------------


class EntryIn(BaseModel):
    term_es: Text = None
    term_en: Text = None
    note: Text = None


@router.get("/glossary")
def glossary_list(deleted: bool = False, conn: psycopg.Connection = Depends(get_conn)) -> dict:
    entries = gl.list_entries(conn, include_deleted=deleted)
    return {
        "count": len(entries),
        "proposed": sum(e.status == "proposed" and e.deleted_at is None for e in entries),
        "include_deleted": deleted,
        "entries": [_entry(e) for e in entries],
    }


@router.post("/glossary")
def glossary_add(
    body: EntryIn, principal: Principal = Depends(require_web), conn: psycopg.Connection = Depends(get_conn)
) -> dict:
    try:
        return _entry(gl.add_entry(conn, principal, body.term_es, body.term_en, body.note))
    except gl.GlossaryError as exc:
        raise _http(exc) from None


@router.patch("/glossary/{entry_id}")
def glossary_edit(
    entry_id: int,
    changes: Annotated[dict[str, Text], Body(max_length=10)],
    principal: Principal = Depends(require_web),
    conn: psycopg.Connection = Depends(get_conn),
) -> dict:
    try:
        return _entry(gl.edit_entry(conn, principal, entry_id, changes))
    except gl.GlossaryError as exc:
        raise _http(exc) from None


@router.post("/glossary/{entry_id}/confirm")
def glossary_confirm(
    entry_id: int, principal: Principal = Depends(require_web), conn: psycopg.Connection = Depends(get_conn)
) -> dict:
    try:
        return _entry(gl.confirm_entry(conn, principal, entry_id))
    except gl.GlossaryError as exc:
        raise _http(exc) from None


@router.delete("/glossary/{entry_id}")
def glossary_delete(
    entry_id: int, principal: Principal = Depends(require_web), conn: psycopg.Connection = Depends(get_conn)
) -> dict:
    try:
        return _entry(gl.delete_entry(conn, principal, entry_id))
    except gl.GlossaryError as exc:
        raise _http(exc) from None


# --- Sinónimos ----------------------------------------------------------------------------------------


class TermIn(BaseModel):
    term: Text = None
    period: Text = None
    note: Text = None


class GroupIn(BaseModel):
    label: Text = None
    note: Text = None
    terms: list[TermIn] = Field(default_factory=list, max_length=100)


@router.get("/synonyms")
def synonyms_list(deleted: bool = False, conn: psycopg.Connection = Depends(get_conn)) -> dict:
    """``deleted=true`` incluye los grupos y términos borrados (con quién y cuándo)."""
    groups = sy.list_groups(conn, include_deleted=deleted)
    return {"count": len(groups), "include_deleted": deleted, "groups": [_group(g) for g in groups]}


@router.post("/synonyms")
def synonyms_add_group(
    body: GroupIn, principal: Principal = Depends(require_web), conn: psycopg.Connection = Depends(get_conn)
) -> dict:
    try:
        return _group(sy.add_group(conn, principal, body.label, body.note, [t.model_dump() for t in body.terms]))
    except sy.SynonymError as exc:
        raise _http(exc) from None


@router.patch("/synonyms/terms/{term_id}")
def synonyms_edit_term(
    term_id: int,
    changes: Annotated[dict[str, Text], Body(max_length=10)],
    principal: Principal = Depends(require_web),
    conn: psycopg.Connection = Depends(get_conn),
) -> dict:
    try:
        return _term(sy.edit_term(conn, principal, term_id, changes))
    except sy.SynonymError as exc:
        raise _http(exc) from None


@router.post("/synonyms/terms/{term_id}/confirm")
def synonyms_confirm_term(
    term_id: int, principal: Principal = Depends(require_web), conn: psycopg.Connection = Depends(get_conn)
) -> dict:
    try:
        return _term(sy.confirm_term(conn, principal, term_id))
    except sy.SynonymError as exc:
        raise _http(exc) from None


@router.delete("/synonyms/terms/{term_id}")
def synonyms_delete_term(
    term_id: int, principal: Principal = Depends(require_web), conn: psycopg.Connection = Depends(get_conn)
) -> dict[str, Any]:
    try:
        sy.delete_term(conn, principal, term_id)
    except sy.SynonymError as exc:
        raise _http(exc) from None
    return {"deleted": True, "id": term_id}


@router.patch("/synonyms/{group_id}")
def synonyms_edit_group(
    group_id: int,
    changes: Annotated[dict[str, Text], Body(max_length=10)],
    principal: Principal = Depends(require_web),
    conn: psycopg.Connection = Depends(get_conn),
) -> dict:
    try:
        return _group(sy.edit_group(conn, principal, group_id, changes))
    except sy.SynonymError as exc:
        raise _http(exc) from None


@router.delete("/synonyms/{group_id}")
def synonyms_delete_group(
    group_id: int, principal: Principal = Depends(require_web), conn: psycopg.Connection = Depends(get_conn)
) -> dict[str, Any]:
    try:
        return _group(sy.delete_group(conn, principal, group_id))
    except sy.SynonymError as exc:
        raise _http(exc) from None


@router.post("/synonyms/{group_id}/terms")
def synonyms_add_term(
    group_id: int, body: TermIn, principal: Principal = Depends(require_web),
    conn: psycopg.Connection = Depends(get_conn),
) -> dict:  # fmt: skip
    try:
        return _term(sy.add_term(conn, principal, group_id, body.term, period=body.period, note=body.note))
    except sy.SynonymError as exc:
        raise _http(exc) from None
