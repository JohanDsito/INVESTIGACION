"""Subida de documentos desde el procesador (Paso API, tarea 6; CLAUDE.md §15).

Los archivos grandes no pasan por la API (Render gratis: 512 MB y puede suspender un servicio
con mucho tráfico de salida):

1. ``POST /uploads``: la API mira por ``sha256`` si el PDF ya está cargado. Si lo está y no se
   pide reemplazar, responde ``already_loaded`` sin tocar nada. Si no, da dos enlaces firmados
   de subida (1 hora): el PDF y el JSON completo comprimido.
2. El procesador sube los dos archivos **directo** al almacenamiento.
3. ``POST /uploads/{sha256}/complete`` con las páginas y los fragmentos (sin ``lines`` ni cajas de
   palabras): la API comprueba que los dos archivos estén y midan lo declarado, carga la base,
   guarda las claves de los archivos, registra quién subió o reemplazó el documento y avisa del
   espacio.

Repetir la subida no duplica nada: el mismo ``sha256`` da los mismos nombres de archivo, y un
documento ya cargado no se vuelve a cargar salvo que se pida reemplazar.

Aceptan la sesión web y el token del procesador (:func:`api.web.auth.require_any`).
"""

from __future__ import annotations

from typing import Annotated, Any

import psycopg
from fastapi import APIRouter, Body, Depends, HTTPException, Path, Query, Request
from pydantic import BaseModel, Field

from api.auth import Principal, record
from api.db.load_json import DOC_ID_PATTERN, LoadError, load_document
from api.db.storage import storage_usage
from api.storage import JSON_TYPE, PDF_TYPE, json_key, pdf_key

from .auth import require_any
from .database import get_conn

router = APIRouter(prefix="/uploads", dependencies=[Depends(require_any)])

UPLOAD_LINK_SECONDS = 3600  # el PDF de 800 páginas puede tardar en subir con una conexión lenta
MAX_FILE_BYTES = 5_000_000_000  # límite de una subida simple en S3 y R2 (5 GB)
SHA256 = r"^[0-9a-f]{64}$"
NO_STORAGE = "El almacenamiento de archivos no está configurado todavía: no se puede subir."
_FILES = (("pdf", pdf_key, PDF_TYPE, "El PDF"), ("json", json_key, JSON_TYPE, "El JSON completo"))


def _store(request: Request):
    store = request.app.state.store
    if store is None:
        raise HTTPException(503, NO_STORAGE)
    return store


def _loaded(conn: psycopg.Connection, sha256: str) -> str | None:
    row = conn.execute("SELECT doc_id FROM documents WHERE sha256 = %s", (sha256,)).fetchone()
    return row[0] if row else None


def _already_loaded(doc_id: str) -> dict:
    return {
        "status": "already_loaded",
        "doc_id": doc_id,
        "message": (
            f"Este PDF ya está cargado como {doc_id}: no se sube de nuevo. Para volver a "
            "cargarlo (por ejemplo, tras reprocesarlo) usa --reemplazar."
        ),
    }


class UploadIn(BaseModel):
    sha256: str = Field(pattern=SHA256)
    source_file: str = Field(min_length=1, max_length=500)
    pdf_size: int = Field(ge=1, le=MAX_FILE_BYTES)
    json_size: int = Field(ge=1, le=MAX_FILE_BYTES)
    replace: bool = False


@router.post("")
def start_upload(body: UploadIn, request: Request, conn: psycopg.Connection = Depends(get_conn)) -> dict:
    store = _store(request)
    existing = _loaded(conn, body.sha256)
    if existing is not None and not body.replace:
        return _already_loaded(existing)
    files = {
        name: {
            "key": key(body.sha256),
            "content_type": content_type,
            "url": store.presigned_put(key(body.sha256), expires_in=UPLOAD_LINK_SECONDS, content_type=content_type),
        }
        for name, key, content_type, _ in _FILES
    }
    return {"status": "upload", "doc_id": existing, "expires_in": UPLOAD_LINK_SECONDS, "files": files}


def _check_files(store, sha256: str, sizes: dict[str, int]) -> None:
    for name, key, _, label in _FILES:
        try:
            found = store.size(key(sha256))
        except Exception:  # red o permisos del servicio: no se carga nada
            raise HTTPException(503, "No se pudo comprobar el almacenamiento de archivos. Inténtalo de nuevo.") from None
        if found is None:
            raise HTTPException(409, f"{label} no está en el almacenamiento. Vuelve a ejecutar la subida.")
        if found != sizes[name]:
            raise HTTPException(
                409,
                f"{label} está incompleto en el almacenamiento ({found} de {sizes[name]} bytes). "
                "Vuelve a ejecutar la subida.",
            )


def _usage(conn: psycopg.Connection) -> tuple[dict, list[str]]:
    usage = storage_usage(conn)
    info = {
        "used_bytes": usage.used_bytes,
        "limit_bytes": usage.limit_bytes,
        "used_ratio": round(usage.used_ratio, 4),
        "warning": usage.warning,
    }
    warnings = []
    if usage.warning:
        warnings.append(
            f"La base de datos pasó el {usage.warn_ratio * 100:.0f} % del límite "
            f"({_mb(usage.used_bytes)} de {_mb(usage.limit_bytes)}). "
            "Revisa el espacio antes de cargar más documentos."
        )
    return info, warnings


def _mb(value: int) -> str:
    return f"{value / 1_000_000:.1f}".replace(".", ",") + " MB"


@router.post("/{sha256}/complete")
def complete_upload(
    request: Request,
    sha256: Annotated[str, Path(pattern=SHA256)],
    data: Annotated[dict[str, Any], Body()],
    pdf_size: Annotated[int, Query(ge=1, le=MAX_FILE_BYTES)],
    json_size: Annotated[int, Query(ge=1, le=MAX_FILE_BYTES)],
    replace: bool = False,
    doc_id: Annotated[str | None, Query(max_length=20)] = None,
    principal: Principal = Depends(require_any),
    conn: psycopg.Connection = Depends(get_conn),
) -> dict:
    store = _store(request)
    document = data.get("document") if isinstance(data.get("document"), dict) else {}
    if document.get("sha256") != sha256:
        raise HTTPException(400, "El JSON no corresponde a este PDF (su sha256 es distinto).")
    if doc_id is not None:
        doc_id = doc_id.strip().upper()
        if not DOC_ID_PATTERN.match(doc_id):
            raise HTTPException(400, f"DOC_ID mal formado: {doc_id}. Debe ser DOC- seguido de 3 o más dígitos.")
    existing = _loaded(conn, sha256)
    if existing is not None and not replace:
        return _already_loaded(existing)
    _check_files(store, sha256, {"pdf": pdf_size, "json": json_size})

    try:
        result = load_document(conn, data, doc_id=doc_id, replace=replace)
    except LoadError as exc:
        raise HTTPException(400, str(exc)) from None
    conn.execute(
        "UPDATE documents SET r2_pdf_key = %s, r2_json_key = %s WHERE id = %s",
        (pdf_key(sha256), json_key(sha256), result.document_id),
    )
    record(
        conn, "document_replaced" if result.replaced else "document_uploaded", principal.username,
        user_id=principal.user_id,
        detail={"doc_id": result.doc_id, "sha256": sha256, "source_file": result.source_file,
                "pages": result.pages, "chunks": result.chunks, "via": principal.kind},
    )  # fmt: skip
    storage, warnings = _usage(conn)
    if result.doc_id_assigned:
        warnings.insert(0, (
            f"{result.doc_id} lo asignó el sistema (documento nuevo). Si este documento ya está en "
            "tu matriz con otro DOC_ID, avisa al desarrollador para corregirlo."
        ))  # fmt: skip
    return {
        "status": "replaced" if result.replaced else "loaded",
        "doc_id": result.doc_id,
        "doc_id_assigned": result.doc_id_assigned,
        "source_file": result.source_file,
        "pages": result.pages,
        "chunks": result.chunks,
        "printed_summary": result.printed_summary,
        "storage": storage,
        "warnings": warnings,
    }
