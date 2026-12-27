"""Carga del JSON del procesador (esquema 1.0) en documents, pages y chunks.

Es una herramienta del backend (pruebas, medición de tamaño y cargas manuales). La subida
definitiva, con la API y R2, es del Paso 3. El procesador nunca se conecta a la base.

- La estructura se valida aquí, antes de tocar la base; los valores (listas, páginas que
  existen, formatos) los valida además la base con sus restricciones.
- Todo se carga en una transacción: si algo falla, no queda nada a medias.
- Sin DOC_ID (ni en el JSON ni indicado), la base asigna el siguiente libre (next_id).
- El mismo PDF (mismo sha256) no entra dos veces. Con ``replace=True`` se sustituyen sus
  páginas y fragmentos, conservando el registro del documento (id, DOC_ID y metadatos).
- Lo que no se busca (líneas originales, cajas de palabras del OCR) no se guarda en la base:
  queda en el JSON completo, que irá a R2.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

SUPPORTED_SCHEMAS = {"1.0", "1.1", "1.2", "1.3"}  # 1.1: páginas ilegibles (0016); 1.2: OCR por verificar (0017); 1.3: OCR forzado (sin migración)
DOC_ID_PATTERN = re.compile(r"^DOC-[0-9]{3,}$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")

_PAGE_COLUMNS = (
    "document_id", "pdf_page", "text_source", "text_layer_status", "printed_page", "printed_value",
    "printed_style", "printed_confidence", "printed_needs_review", "printed_raw", "clean_text",
    "ocr_needs_review",
)  # fmt: skip
_CHUNK_COLUMNS = (
    "document_id", "chunk_index", "text", "overlap_prev", "pdf_page_start", "pdf_page_end",
    "printed_page_start", "printed_page_end", "printed_confidence_start", "printed_confidence_end",
    "page_spans",
)  # fmt: skip


class LoadError(Exception):
    """No se pudo cargar el documento. El mensaje está en español."""


@dataclass(frozen=True)
class LoadResult:
    document_id: int
    doc_id: str
    source_file: str
    pages: int
    chunks: int
    replaced: bool
    printed_summary: dict[str, int]
    doc_id_assigned: bool = False  # True si el DOC_ID lo asignó el sistema en esta carga


def read_document(path: Path) -> dict[str, Any]:
    path = Path(path)
    if not path.is_file():
        raise LoadError(f"No existe el archivo: {path}")
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise LoadError(f"El archivo no es un JSON válido en UTF-8: {path} ({exc})") from exc


# --- Validación de estructura ----------------------------------------------------------------


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def validate_document(data: Any) -> list[str]:
    """Errores de estructura, con la ruta del campo (``$.pages[3].printed``). Vacía si es válido."""
    if not isinstance(data, dict):
        return ["$: debe ser un objeto JSON"]
    errors: list[str] = []
    for key, kind in (
        ("schema_version", str), ("processor_version", str), ("document", dict), ("config", dict),
        ("manual_rules", list), ("pages", list), ("chunks", list),
    ):  # fmt: skip
        if not isinstance(data.get(key), kind):
            errors.append(f"$.{key}: falta o tiene un tipo incorrecto")
    if errors:
        return errors
    if data["schema_version"] not in SUPPORTED_SCHEMAS:
        errors.append(
            f"$.schema_version: versión {data['schema_version']!r} no soportada "
            f"(soportadas: {', '.join(sorted(SUPPORTED_SCHEMAS))})"
        )

    doc = data["document"]
    if not isinstance(doc.get("sha256"), str) or not _SHA256.match(doc["sha256"]):
        errors.append("$.document.sha256: deben ser 64 caracteres hexadecimales en minúscula")
    if not isinstance(doc.get("source_file"), str) or not doc["source_file"]:
        errors.append("$.document.source_file: falta el nombre del archivo")
    if not isinstance(doc.get("printed_page_summary"), dict):
        errors.append("$.document.printed_page_summary: falta o no es un objeto")
    if doc.get("doc_id") is not None and not isinstance(doc["doc_id"], str):
        errors.append("$.document.doc_id: debe ser texto o null")
    page_count = doc.get("page_count")
    if not _is_int(page_count) or page_count < 1:
        errors.append("$.document.page_count: debe ser un entero positivo")
    elif len(data["pages"]) != page_count:
        errors.append(
            f"$.document.page_count: dice {page_count} pero hay {len(data['pages'])} páginas"
        )

    for i, page in enumerate(data["pages"]):
        errors.extend(_page_errors(f"$.pages[{i}]", page, i + 1))
        if data["schema_version"] not in {"1.0", "1.1"} and isinstance(page, dict) and page.get("text_source") == "ocr":
            ocr = page.get("ocr")
            if not isinstance(ocr, dict) or not isinstance(ocr.get("needs_review"), bool):
                errors.append(f"$.pages[{i}].ocr.needs_review: falta (esquema 1.2 o posterior: página con OCR)")
    n_pages = len(data["pages"])
    for i, chunk in enumerate(data["chunks"]):
        errors.extend(_chunk_errors(f"$.chunks[{i}]", chunk, i + 1, n_pages))
    return errors


def _page_errors(path: str, page: Any, expected_number: int) -> list[str]:
    if not isinstance(page, dict):
        return [f"{path}: debe ser un objeto"]
    errors = []
    if page.get("pdf_page") != expected_number:
        errors.append(f"{path}.pdf_page: se esperaba {expected_number}, hay {page.get('pdf_page')!r}")
    if not isinstance(page.get("text_source"), str):
        errors.append(f"{path}.text_source: falta")
    layer = page.get("text_layer")
    if not isinstance(layer, dict) or not isinstance(layer.get("status"), str):
        errors.append(f"{path}.text_layer.status: falta")
    printed = page.get("printed")
    needed = ("page", "value", "style", "confidence", "needs_review", "raw")
    if not isinstance(printed, dict) or any(key not in printed for key in needed):
        errors.append(f"{path}.printed: faltan campos ({', '.join(needed)})")
    elif not isinstance(printed["needs_review"], bool):
        errors.append(f"{path}.printed.needs_review: debe ser verdadero o falso")
    clean = page.get("clean")
    if not isinstance(clean, dict) or not isinstance(clean.get("text"), str):
        errors.append(f"{path}.clean.text: falta el texto limpio")
    return errors


def _chunk_errors(path: str, chunk: Any, expected_index: int, n_pages: int) -> list[str]:
    if not isinstance(chunk, dict):
        return [f"{path}: debe ser un objeto"]
    errors = []
    if chunk.get("index") != expected_index:
        errors.append(f"{path}.index: se esperaba {expected_index}, hay {chunk.get('index')!r}")
    if not isinstance(chunk.get("text"), str) or not chunk["text"]:
        errors.append(f"{path}.text: falta o está vacío")
    if not _is_int(chunk.get("overlap_prev")):
        errors.append(f"{path}.overlap_prev: debe ser un entero")
    start, end = chunk.get("pdf_page_start"), chunk.get("pdf_page_end")
    if not (_is_int(start) and _is_int(end) and 1 <= start <= end <= n_pages):
        errors.append(
            f"{path}: páginas {start!r}–{end!r} fuera del documento (1–{n_pages}) o en desorden"
        )
    spans = chunk.get("page_spans")
    if not isinstance(spans, list) or not spans or not all(isinstance(s, dict) for s in spans):
        errors.append(f"{path}.page_spans: debe ser una lista no vacía de objetos")
    for key in ("printed_confidence_start", "printed_confidence_end"):
        if not isinstance(chunk.get(key), str):
            errors.append(f"{path}.{key}: falta")
    return errors


# --- Carga ------------------------------------------------------------------------------------


def _page_row(document_id: int, page: dict) -> tuple:
    printed = page["printed"]
    return (
        document_id, page["pdf_page"], page["text_source"], page["text_layer"]["status"],
        printed["page"], printed["value"], printed["style"], printed["confidence"],
        printed["needs_review"], printed["raw"], page["clean"]["text"], _ocr_needs_review(page),
    )  # fmt: skip


def _ocr_needs_review(page: dict) -> bool:
    """JSON 1.2: el OCR dejó líneas con tinta sin leer. Antes de 1.2 no se medía: falso."""
    ocr = page.get("ocr")
    return bool(isinstance(ocr, dict) and ocr.get("needs_review"))


def _chunk_row(document_id: int, chunk: dict) -> tuple:
    return (
        document_id, chunk["index"], chunk["text"], chunk["overlap_prev"], chunk["pdf_page_start"],
        chunk["pdf_page_end"], chunk["printed_page_start"], chunk["printed_page_end"],
        chunk["printed_confidence_start"], chunk["printed_confidence_end"],
        json.dumps(chunk["page_spans"], ensure_ascii=False),
    )  # fmt: skip


def _copy(conn: psycopg.Connection, table: str, columns: tuple[str, ...], rows) -> None:
    with conn.cursor() as cur:
        with cur.copy(f"COPY public.{table} ({', '.join(columns)}) FROM STDIN") as copy:
            for row in rows:
                copy.write_row(row)


def _database_error(exc: psycopg.Error) -> LoadError:
    diag = exc.diag
    detail = diag.constraint_name or diag.column_name or diag.message_primary or str(exc)
    return LoadError(
        f"La base de datos rechazó los datos ({detail}). No se cargó nada. "
        f"Detalle: {diag.message_primary or exc}"
    )


def load_document(
    conn: psycopg.Connection,
    data: dict[str, Any],
    doc_id: str | None = None,
    replace: bool = False,
) -> LoadResult:
    """Carga un documento procesado. ``doc_id`` manda sobre el del JSON; sin ninguno, la
    base asigna el siguiente DOC_ID libre (o se conserva el actual al reemplazar)."""
    errors = validate_document(data)
    if errors:
        shown = "\n- ".join(errors[:20])
        more = f"\n(y {len(errors) - 20} errores más)" if len(errors) > 20 else ""
        raise LoadError(f"El JSON no es válido:\n- {shown}{more}")

    doc = data["document"]
    doc_id = doc_id or doc.get("doc_id")
    if doc_id is not None and not DOC_ID_PATTERN.match(doc_id):
        raise LoadError(f"DOC_ID mal formado: {doc_id!r}. Debe ser DOC- seguido de 3 o más dígitos.")

    metadata = {
        "source_file": doc["source_file"],
        "page_count": doc["page_count"],
        "schema_version": data["schema_version"],
        "processor_version": data["processor_version"],
        "processing_config": Jsonb(data["config"]),
        "manual_rules": Jsonb(data["manual_rules"]),
        "printed_page_summary": Jsonb(doc["printed_page_summary"]),
    }
    try:
        with conn.transaction():
            same_pdf = conn.execute(
                "SELECT id, doc_id FROM public.documents WHERE sha256 = %s FOR UPDATE",
                (doc["sha256"],),
            ).fetchone()
            if same_pdf is not None:
                document_id, existing_doc_id = same_pdf
                if not replace:
                    raise LoadError(
                        f"Este PDF ya está cargado como {existing_doc_id}. "
                        "Para volver a cargarlo (por ejemplo, tras reprocesarlo) usa --reemplazar."
                    )
                if doc_id is not None and doc_id != existing_doc_id:
                    raise LoadError(
                        f"Este PDF ya está cargado como {existing_doc_id}; al reemplazar no se "
                        f"cambia su DOC_ID (se pidió {doc_id})."
                    )
                assignments = ", ".join(f"{column} = %({column})s" for column in metadata)
                conn.execute(
                    f"UPDATE public.documents SET {assignments} WHERE id = %(id)s",
                    {**metadata, "id": document_id},
                )
                conn.execute("DELETE FROM public.chunks WHERE document_id = %s", (document_id,))
                conn.execute("DELETE FROM public.pages WHERE document_id = %s", (document_id,))
                final_doc_id = existing_doc_id
            else:
                if doc_id is not None:
                    other = conn.execute(
                        "SELECT source_file FROM public.documents WHERE doc_id = %s", (doc_id,)
                    ).fetchone()
                    if other is not None:
                        raise LoadError(f"{doc_id} ya corresponde a otro archivo ({other[0]}).")
                # doc_id NULL: el disparador de la base asigna el siguiente libre.
                columns = ", ".join(["doc_id", "sha256", *metadata])
                marks = ", ".join(f"%({c})s" for c in ["doc_id", "sha256", *metadata])
                document_id, final_doc_id = conn.execute(
                    f"INSERT INTO public.documents ({columns}) VALUES ({marks}) RETURNING id, doc_id",
                    {**metadata, "doc_id": doc_id, "sha256": doc["sha256"]},
                ).fetchone()

            _copy(conn, "pages", _PAGE_COLUMNS, (_page_row(document_id, p) for p in data["pages"]))
            _copy(conn, "chunks", _CHUNK_COLUMNS, (_chunk_row(document_id, c) for c in data["chunks"]))
    except psycopg.Error as exc:
        raise _database_error(exc) from exc

    return LoadResult(
        document_id=document_id,
        doc_id=final_doc_id,
        source_file=doc["source_file"],
        pages=len(data["pages"]),
        chunks=len(data["chunks"]),
        replaced=same_pdf is not None,
        printed_summary=dict(doc["printed_page_summary"]),
        doc_id_assigned=same_pdf is None and doc_id is None,
    )
