"""Rutas de evidencias y de las listas del formulario (Paso 4, tarea 2; CLAUDE.md §16).

Solo sesión web (el token del procesador recibe 403). La lógica está en :mod:`api.evidences`;
aquí solo se traducen sus errores (400 dato no válido, 404 no existe) y se da forma al JSON.
Cada página lleva su confianza y ``is_sure``: una página dudosa nunca se ve como segura.
"""

from __future__ import annotations

from typing import Annotated, Any

import psycopg
from fastapi import APIRouter, Body, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from api import evidences as ev
from api.auth import Principal
from api.library import normalize_doc_id

from .auth import require_web
from .database import get_conn
from .library import MAX_QUOTE, _documents, _page

router = APIRouter(dependencies=[Depends(require_web)])

# Tope del tamaño de la petición; el límite real (con mensaje en español) lo pone api.evidences.
FieldValue = Annotated[str | None, Field(max_length=5 * ev.MAX_FIELD_CHARS)]


def _evidence(e: ev.Evidence) -> dict:
    # La evidencia no guarda la marca «OCR por verificar»: no se envía, para no darla por comprobada.
    pages = [{k: v for k, v in _page(p).items() if k != "ocr_review"} for p in e.pages]
    out = {
        "evid_id": e.evid_id,
        "doc_id": e.doc_id,
        "title": e.title,
        "source_file": e.source_file,
        "registered_on": e.registered_on.isoformat(),
        "evidence_status": e.evidence_status,
        "primary_source_consulted": e.primary_source_consulted,
        "quote": e.quote,
        "page_locator": e.page_locator,
        "claim": e.claim,
        "theory_code": e.theory_code,
        "hypothesis": e.hypothesis,
        "contrast_doc_id": e.contrast_doc_id,
        "verification_status": e.verification_status,
        "support_strength": e.support_strength,
        "epistemic_risk": e.epistemic_risk,
        "locator": e.locator,
        "notes": e.notes,
        "pdf_page_start": e.pdf_page_start,
        "pdf_page_end": e.pdf_page_end,
        "pages": pages,
        "pages_are_sure": bool(pages) and all(p["is_sure"] for p in pages),
        "has_chunk": e.chunk_id is not None,
        "exported_at": e.exported_at.isoformat() if e.exported_at else None,
        "discarded": e.discarded_at is not None,
        "discarded_at": e.discarded_at.isoformat() if e.discarded_at else None,
        "discard_reason": e.discard_reason,
        "created_at": e.created_at.isoformat(),
        "updated_at": e.updated_at.isoformat(),
        "verifier_passage": e.verifier_passage,
        "verifier_similarity": e.verifier_similarity,
    }
    if e.ocr_review_pages:  # solo cuando la había al guardarla
        out["ocr_review_pages"] = list(e.ocr_review_pages)
    if e.history is not None:
        out["history"] = [
            {"action": h.action, "username": h.username, "at": h.at.isoformat(), "detail": h.detail}
            for h in e.history
        ]
    return out


def _result(r: ev.EvidenceResult) -> dict:
    return {
        "evidence": _evidence(r.evidence),
        "warnings": list(r.warnings),
        "changed": list(r.changed),
        "similarity": r.similarity,
    }


def _translate(exc: Exception) -> HTTPException:
    return HTTPException(404 if isinstance(exc, ev.EvidenceNotFound) else 400, str(exc))


@router.get("/lists")
def lists_route(conn: psycopg.Connection = Depends(get_conn)) -> dict:
    return ev.lists(conn)


class EvidenceIn(BaseModel):
    """Desde un fragmento: ``doc_id``, ``chunk_index``, ``excerpt`` (y ``start``, su posición en
    el fragmento). Desde el verificador: ``doc_id``, ``quote`` y ``pdf_page`` (donde empieza la
    aparición elegida). ``fields``: lo que elige el investigador."""

    doc_id: str = Field(min_length=1, max_length=20)
    chunk_index: int | None = Field(default=None, ge=1)
    excerpt: str | None = Field(default=None, max_length=MAX_QUOTE)
    start: int | None = Field(default=None, ge=0)
    quote: str | None = Field(default=None, max_length=MAX_QUOTE)
    pdf_page: int | None = Field(default=None, ge=1)
    fields: dict[str, FieldValue] = Field(default_factory=dict, max_length=50)


def _chunk_id(conn: psycopg.Connection, doc_id: str, chunk_index: int) -> int:
    row = conn.execute(
        "SELECT c.id FROM chunks c JOIN documents d ON d.id = c.document_id "
        "WHERE d.doc_id = %s AND c.chunk_index = %s",
        (doc_id, chunk_index),
    ).fetchone()
    if row is None:
        exists = conn.execute("SELECT 1 FROM documents WHERE doc_id = %s", (doc_id,)).fetchone()
        if exists is None:
            raise ev.EvidenceNotFound(f"No existe el documento {doc_id}.")
        raise ev.EvidenceNotFound(
            f"El fragmento {chunk_index} de {doc_id} ya no existe (quizá se reprocesó): busca de nuevo."
        )
    return row[0]


class LocateIn(BaseModel):
    """El trozo marcado en un fragmento (``start``: su posición, si se repite)."""

    doc_id: str = Field(min_length=1, max_length=20)
    chunk_index: int = Field(ge=1)
    excerpt: str = Field(max_length=MAX_QUOTE)
    start: int | None = Field(default=None, ge=0)


@router.post("/evidences/locate")
def locate_route(body: LocateIn, conn: psycopg.Connection = Depends(get_conn)) -> dict:
    """Página exacta del trozo marcado, antes de guardar: no guarda nada ni gasta EVID_ID."""
    doc_id = normalize_doc_id(body.doc_id)
    try:
        found = ev.locate_in_chunk(conn, _chunk_id(conn, doc_id, body.chunk_index), body.excerpt,
                                   start_hint=body.start)  # fmt: skip
    except (ev.EvidenceError, ev.EvidenceNotFound) as exc:
        raise _translate(exc) from None
    pages = [_page(p) for p in found.excerpt.pages]
    return {
        "doc_id": doc_id,
        "chunk_index": body.chunk_index,
        "excerpt": found.excerpt.text,
        "start": found.excerpt.start,
        "end": found.excerpt.end,
        "page_label": found.page_label,
        "pages": pages,
        "pages_are_sure": bool(pages) and all(p["is_sure"] for p in pages),
        "exact_pages": found.excerpt.exact_pages,
        "warnings": list(found.warnings),
    }


@router.post("/evidences", status_code=201)
def save_route(
    body: EvidenceIn,
    principal: Principal = Depends(require_web),
    conn: psycopg.Connection = Depends(get_conn),
) -> dict:
    from_chunk = body.chunk_index is not None or body.excerpt is not None
    from_quote = body.quote is not None or body.pdf_page is not None
    if from_chunk == from_quote:
        raise HTTPException(
            400, "Indica el fragmento y el trozo que citas, o la cita verificada y su página del PDF (no ambos)."
        )
    if from_chunk and (body.chunk_index is None or body.excerpt is None):
        raise HTTPException(400, "Para guardar desde un fragmento hacen falta el fragmento y el trozo que citas.")
    if from_quote and (body.quote is None or body.pdf_page is None):
        raise HTTPException(400, "Para guardar una cita verificada hacen falta la cita y su página del PDF.")
    doc_id = normalize_doc_id(body.doc_id)
    try:
        if from_chunk:
            chunk_id = _chunk_id(conn, doc_id, body.chunk_index)
            result = ev.save_from_chunk(conn, principal, chunk_id, body.excerpt, body.fields, start_hint=body.start)
        else:
            result = ev.save_from_quote(conn, principal, doc_id, body.quote, body.pdf_page, body.fields)
    except (ev.EvidenceError, ev.EvidenceNotFound) as exc:
        raise _translate(exc) from None
    return _result(result)


@router.get("/evidences")
def list_route(
    include_discarded: bool = False,
    doc: Annotated[str | None, Query(max_length=20)] = None,
    conn: psycopg.Connection = Depends(get_conn),
) -> dict:
    docs = _documents(conn, [doc] if doc else None)
    items = ev.list_evidences(conn, include_discarded=include_discarded, doc_id=docs[0] if docs else None)
    return {"count": len(items), "include_discarded": include_discarded, "evidences": [_evidence(e) for e in items]}


@router.get("/evidences/{evid_id}")
def detail_route(evid_id: str, conn: psycopg.Connection = Depends(get_conn)) -> dict:
    try:
        return _evidence(ev.get_evidence(conn, evid_id, with_history=True))
    except ev.EvidenceNotFound as exc:
        raise _translate(exc) from None


@router.patch("/evidences/{evid_id}")
def edit_route(
    evid_id: str,
    changes: Annotated[dict[str, FieldValue], Body(max_length=50)],
    principal: Principal = Depends(require_web),
    conn: psycopg.Connection = Depends(get_conn),
) -> dict:
    """Cambia los campos enviados (``null`` o texto vacío los vacía). Cita, DOC_ID y páginas no."""
    try:
        return _result(ev.update_evidence(conn, principal, evid_id, changes))
    except (ev.EvidenceError, ev.EvidenceNotFound) as exc:
        raise _translate(exc) from None


class DiscardIn(BaseModel):
    reason: str = Field(max_length=5 * ev.MAX_FIELD_CHARS)


class RestoreIn(BaseModel):
    note: str | None = Field(default=None, max_length=5 * ev.MAX_FIELD_CHARS)


@router.post("/evidences/{evid_id}/discard")
def discard_route(
    evid_id: str,
    body: DiscardIn,
    principal: Principal = Depends(require_web),
    conn: psycopg.Connection = Depends(get_conn),
) -> dict:
    try:
        return _result(ev.discard(conn, principal, evid_id, body.reason))
    except (ev.EvidenceError, ev.EvidenceNotFound) as exc:
        raise _translate(exc) from None


@router.post("/evidences/{evid_id}/restore")
def restore_route(
    evid_id: str,
    body: RestoreIn,
    principal: Principal = Depends(require_web),
    conn: psycopg.Connection = Depends(get_conn),
) -> dict[str, Any]:
    try:
        return _result(ev.restore(conn, principal, evid_id, body.note))
    except (ev.EvidenceError, ev.EvidenceNotFound) as exc:
        raise _translate(exc) from None
