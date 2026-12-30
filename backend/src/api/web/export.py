"""Rutas de «Exportar a mi matriz» (Paso 5, CLAUDE.md §23).

Solo sesión web (el token del procesador y el del programa del PC reciben 403). La lógica está en
:mod:`api.export`. Descargar el archivo no marca nada: solo «Ya las pegué en mi matriz» marca como
exportado lo que iba en el archivo y no cambió desde entonces.
"""

from __future__ import annotations

from datetime import datetime

import psycopg
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from api import evidences as ev
from api import export as ex
from api.auth import Principal

from .auth import require_web
from .database import get_conn
from .evidences import _evidence

router = APIRouter(dependencies=[Depends(require_web)])

XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MAX_ITEMS = 5000


class EvidenceRef(BaseModel):
    evid_id: str = Field(min_length=1, max_length=20)
    updated_at: datetime


class DocumentRef(BaseModel):
    doc_id: str = Field(min_length=1, max_length=20)
    updated_at: datetime


class Snapshot(BaseModel):
    """Lo que la pantalla mostró, con el ``updated_at`` de cada elemento."""

    evidences: list[EvidenceRef] = Field(default_factory=list, max_length=MAX_ITEMS)
    documents: list[DocumentRef] = Field(default_factory=list, max_length=MAX_ITEMS)


class DiscardRef(BaseModel):
    evid_id: str = Field(min_length=1, max_length=20)
    discarded_at: datetime


class AckIn(BaseModel):
    items: list[DiscardRef] = Field(max_length=MAX_ITEMS)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _today(conn: psycopg.Connection):
    return conn.execute("SELECT (now() AT TIME ZONE 'America/Bogota')::date").fetchone()[0]


@router.get("/export/matrix")
def summary_route(conn: psycopg.Connection = Depends(get_conn)) -> dict:
    p = ex.pending(conn)
    snapshot = p.snapshot
    return {
        "documents": [
            {"doc_id": d.doc_id, "title": d.title, "source_file": d.source_file, "authors": d.authors,
             "year_period": d.year_period, "updated_at": _iso(d.updated_at)}
            for d in p.documents
        ],
        "new": [_evidence(e) for e in p.new],
        "changed": [_evidence(e) for e in p.changed],
        "discarded": [
            {"evid_id": d.evid_id, "doc_id": d.doc_id, "discarded_at": _iso(d.discarded_at),
             "discard_reason": d.discard_reason, "exported_at": _iso(d.exported_at)}
            for d in p.discarded
        ],
        "warnings": p.warnings,
        "rows": {"sheet09_last": p.sheet09_last_row, "sheet09_limit": ex.SHEET09_LAST_FORMULA_ROW,
                 "sheet01_last": p.sheet01_last_row, "sheet01_limit": ex.SHEET01_LOOKUP_LAST_ROW},
        "snapshot": {
            "evidences": [{"evid_id": i["evid_id"], "updated_at": _iso(i["updated_at"])} for i in snapshot["evidences"]],
            "documents": [{"doc_id": i["doc_id"], "updated_at": _iso(i["updated_at"])} for i in snapshot["documents"]],
        },
    }  # fmt: skip


def _plain(body: Snapshot) -> dict:
    return {"evidences": [i.model_dump() for i in body.evidences], "documents": [i.model_dump() for i in body.documents]}


@router.post("/export/matrix/file")
def file_route(
    body: Snapshot,
    principal: Principal = Depends(require_web),
    conn: psycopg.Connection = Depends(get_conn),
) -> Response:
    today = _today(conn)
    try:
        data = ex.export_file(conn, principal, _plain(body), today=today)
    except ex.ExportChanged as exc:
        raise HTTPException(409, str(exc)) from None
    except ex.ExportError as exc:
        raise HTTPException(400, str(exc)) from None
    filename = f"para_mi_matriz_{today.isoformat()}.xlsx"
    return Response(data, media_type=XLSX_TYPE,
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})  # fmt: skip


@router.post("/export/matrix/confirm")
def confirm_route(
    body: Snapshot,
    principal: Principal = Depends(require_web),
    conn: psycopg.Connection = Depends(get_conn),
) -> dict:
    try:
        result = ex.confirm(conn, principal, _plain(body))
    except ex.ExportError as exc:
        raise HTTPException(400, str(exc)) from None
    return {"evidences": result.evidences, "documents": result.documents, "skipped": result.skipped,
            "warnings": result.warnings}  # fmt: skip


@router.post("/export/matrix/discards/ack")
def ack_route(
    body: AckIn,
    principal: Principal = Depends(require_web),
    conn: psycopg.Connection = Depends(get_conn),
) -> dict:
    try:
        result = ex.acknowledge_discards(conn, principal, [i.model_dump() for i in body.items])
    except ex.ExportError as exc:
        raise HTTPException(400, str(exc)) from None
    return {"acknowledged": result.acknowledged, "skipped": result.skipped, "warnings": result.warnings}
