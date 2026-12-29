"""Rutas de búsqueda, verificador de citas y documentos (Paso API, tarea 3; CLAUDE.md §15).

Todas exigen sesión web (:func:`api.web.auth.require_web`): devuelven texto con derechos de
autor. La página de cada resultado va con su confianza y su etiqueta completa (regla "mejor nulo
que equivocado"): ``is_sure`` solo es verdadero si la página impresa es segura.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Annotated

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from api.auth import Principal, record
from api.library import FORM_FIELDS, UnknownDocuments, check_doc_ids, clean_form, get_document, list_documents, update_form
from api.search.compile import QueryError
from api.search.engine import APPROXIMATE, DEFAULT_LIMIT, UNRANKED, UNRANKED_ORDER, Hit, search
from api.search.pages import PageRef, page_label
from api.search.verify import MATCH, NOT_FOUND, PARTIAL, QuoteMatch, normalize, verdict_for, verify

from .auth import require_web
from .database import get_conn

router = APIRouter(dependencies=[Depends(require_web)])

MAX_LIMIT = 200
MAX_QUERY = 500
MAX_QUOTE = 20_000
PDF_LINK_SECONDS = 300  # el enlace al PDF vence en 5 minutos (criterio 6 del Paso API)
NO_STORAGE = "El almacenamiento de los PDF no está configurado todavía."
_VERDICT_CODES = {MATCH: "match", PARTIAL: "partial", NOT_FOUND: "not_found"}


def _page(p: PageRef) -> dict:
    return {
        "pdf_page": p.pdf_page,
        "printed_page": p.printed_page,
        "confidence": p.confidence,
        "needs_review": p.needs_review,
        "raw": p.raw,
        "is_sure": p.is_sure,
        "label": page_label(p),
        "ocr_review": p.ocr_review,  # OCR con líneas sin leer: puede faltar texto (revisar la imagen)
    }


def _hit(h: Hit) -> dict:
    approximate = h.source == APPROXIMATE
    return {
        "ref": h.ref,
        "doc_id": h.doc_id,
        "title": h.title,
        "source_file": h.source_file,
        "chunk_index": h.chunk_index,
        "source": "approximate" if approximate else "exact",
        "source_label": h.source,
        "score": h.score,
        "similarity": h.similarity,
        "page_label": h.page_label,
        "match_pages": [_page(p) for p in h.match_pages],
        "pages": [_page(p) for p in h.pages],
        "text": h.text,
        "highlights": [list(span) for span in h.highlights],
    }


def _documents(conn: psycopg.Connection, doc_ids: list[str] | None) -> list[str] | None:
    try:
        return check_doc_ids(conn, doc_ids)
    except UnknownDocuments as exc:
        raise HTTPException(400, str(exc)) from None


@router.get("/search")
def search_route(
    request: Request,
    q: Annotated[str, Query(min_length=1, max_length=MAX_QUERY)],
    doc: Annotated[list[str] | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
    synonyms: bool = True,
    approximate: bool = True,
    approximate_full: bool = False,
    conn: psycopg.Connection = Depends(get_conn),
) -> dict:
    """Búsqueda. ``ranked`` falso: demasiadas coincidencias para ordenarlas (se muestran "sin
    ordenar por relevancia", alternando documentos) y ``doc_counts`` dice cuántas hay en cada
    documento. ``approximate_status`` ``cut``: la aproximada se cortó; se puede repetir con
    ``approximate_full=true`` y uno o más ``doc``, sin el corte."""
    settings = request.app.state.settings
    docs = _documents(conn, doc)
    try:
        result = search(
            conn, q, doc_ids=docs, limit=limit, approximate=approximate, synonyms=synonyms,
            rank_limit=settings.rank_limit, approximate_timeout_ms=settings.approximate_timeout_ms,
            approximate_full=approximate_full,
        )  # fmt: skip
    except QueryError as exc:
        raise HTTPException(400, str(exc)) from None
    return {
        "query": q,
        "doc_ids": docs,
        "warnings": list(result.warnings),
        "notes": list(result.notes),
        "synonyms": synonyms,
        "approximate": approximate or approximate_full,
        "ranked": result.ranked,
        "order": "relevance" if result.ranked else "library",
        "order_label": "por relevancia" if result.ranked else f"{UNRANKED} ({UNRANKED_ORDER})",
        "total": result.total,
        "total_is_upper_bound": result.total_is_upper_bound,
        "approximate_status": result.approximate_status,
        "approximate_total": result.approximate_total,
        "doc_counts": [
            {"doc_id": c.doc_id, "title": c.title, "source_file": c.source_file, "count": c.count}
            for c in result.doc_counts
        ],
        "hits": [_hit(h) for h in result.hits],
    }


class VerifyIn(BaseModel):
    quote: str = Field(min_length=1, max_length=MAX_QUOTE)
    doc_ids: list[str] | None = Field(default=None, max_length=100)


def _match(m: QuoteMatch) -> dict:
    verdict = verdict_for(m.similarity)
    return {
        "doc_id": m.doc_id,
        "title": m.title,
        "source_file": m.source_file,
        "similarity": round(m.similarity, 1),
        "verdict": verdict,
        "verdict_code": _VERDICT_CODES[verdict],
        "page_label": m.page_label,
        "pages": [_page(p) for p in m.pages],
        "passage": m.passage,
    }


@router.post("/verify")
def verify_route(body: VerifyIn, conn: psycopg.Connection = Depends(get_conn)) -> dict:
    if not normalize(body.quote)[0]:
        raise HTTPException(400, "Escribe la cita que quieres verificar.")
    docs = _documents(conn, body.doc_ids)
    result = verify(conn, body.quote, doc_ids=docs)
    return {
        "doc_ids": docs,
        "similarity": round(result.similarity, 1),
        "verdict": result.verdict,
        "verdict_code": _VERDICT_CODES[result.verdict],
        "pieces": result.pieces,
        "uses_synonyms": False,
        "matches": [_match(m) for m in result.matches],
        "closest": _match(result.closest) if result.closest else None,
    }


def _jsonable(row: dict) -> dict:
    return {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in row.items()}


@router.get("/documents")
def documents_route(conn: psycopg.Connection = Depends(get_conn)) -> dict:
    docs = [_jsonable(d) for d in list_documents(conn)]
    return {"count": len(docs), "documents": docs}


@router.get("/documents/{doc_id}")
def document_route(doc_id: str, conn: psycopg.Connection = Depends(get_conn)) -> dict:
    doc = get_document(conn, doc_id)
    if doc is None:
        raise HTTPException(404, f"No existe el documento {doc_id.strip().upper()}.")
    return _jsonable(doc)


class FormIn(BaseModel):
    """Ficha editable de un documento (CLAUDE.md §20). Un texto vacío borra el campo."""

    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(default=None, max_length=FORM_FIELDS["title"][1])
    authors: str | None = Field(default=None, max_length=FORM_FIELDS["authors"][1])
    year_period: str | None = Field(default=None, max_length=FORM_FIELDS["year_period"][1])
    institution: str | None = Field(default=None, max_length=FORM_FIELDS["institution"][1])


@router.patch("/documents/{doc_id}")
def edit_document_route(
    doc_id: str,
    body: FormIn,
    principal: Principal = Depends(require_web),
    conn: psycopg.Connection = Depends(get_conn),
) -> dict:
    """Edita la ficha (título, autores, año o período, institución). El registro de acciones guarda
    quién, el DOC_ID y los nombres de los campos cambiados, sin sus valores."""
    sent = body.model_dump(exclude_unset=True)
    if not sent:
        raise HTTPException(400, "Indica al menos un campo de la ficha para cambiar.")
    changed = update_form(conn, doc_id, clean_form(sent))
    wanted = doc_id.strip().upper()
    if changed is None:
        raise HTTPException(404, f"No existe el documento {wanted}.")
    if changed:
        record(conn, "document_edited", principal.username, user_id=principal.user_id,
               detail={"doc_id": wanted, "campos": changed})  # fmt: skip
    return {"document": _jsonable(get_document(conn, wanted)), "changed": changed}


@router.get("/documents/{doc_id}/pdf")
def document_pdf_route(
    doc_id: str,
    request: Request,
    principal: Principal = Depends(require_web),
    conn: psycopg.Connection = Depends(get_conn),
) -> dict:
    """Enlace firmado al PDF, que vence en 5 minutos. El bucket es privado: sin este enlace no
    se puede leer. La interfaz pide el enlace (con la sesión) y lo abre. El registro de acciones
    anota quién lo pidió y de qué documento, sin el enlace."""
    wanted = doc_id.strip().upper()
    row = conn.execute(
        "SELECT doc_id, source_file, r2_pdf_key FROM documents WHERE doc_id = %s", (wanted,)
    ).fetchone()
    if row is None:
        raise HTTPException(404, f"No existe el documento {wanted}.")
    store = request.app.state.store
    if store is None:
        raise HTTPException(503, NO_STORAGE)
    found_id, source_file, key = row
    if not key:
        raise HTTPException(404, f"El PDF de {found_id} no está guardado en el almacenamiento.")
    url = store.presigned_get(key, expires_in=PDF_LINK_SECONDS, filename=source_file)
    record(conn, "pdf_link", principal.username, user_id=principal.user_id, detail={"doc_id": found_id})
    expires_at = datetime.now(timezone.utc) + timedelta(seconds=PDF_LINK_SECONDS)
    return {
        "doc_id": found_id,
        "filename": source_file,
        "url": url,
        "expires_in": PDF_LINK_SECONDS,
        "expires_at": expires_at.isoformat(timespec="seconds"),
    }
