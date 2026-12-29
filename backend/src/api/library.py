"""Documentos de la biblioteca: lista, ficha y comprobación de DOC_ID (lo usan la API y los comandos)."""

from __future__ import annotations

from typing import Sequence

import psycopg
from psycopg.rows import dict_row


class UnknownDocuments(LookupError):
    def __init__(self, missing: Sequence[str]) -> None:
        super().__init__(missing)
        self.missing = list(missing)

    def __str__(self) -> str:
        return "No hay ningún documento cargado con DOC_ID " + ", ".join(self.missing) + "."


def normalize_doc_id(doc_id: str) -> str:
    return doc_id.strip().upper()


def check_doc_ids(conn: psycopg.Connection, doc_ids: Sequence[str] | None) -> list[str] | None:
    """DOC_ID normalizados y sin repetir; ``UnknownDocuments`` si alguno no está cargado."""
    if not doc_ids:
        return None
    wanted = list(dict.fromkeys(normalize_doc_id(d) for d in doc_ids))
    found = {r[0] for r in conn.execute("SELECT doc_id FROM documents WHERE doc_id = ANY(%s)", (wanted,))}
    missing = [d for d in wanted if d not in found]
    if missing:
        raise UnknownDocuments(missing)
    return wanted


_SUMMARY_COLUMNS = """
    d.doc_id, d.title, d.authors, d.year_period, d.source_type, d.institution, d.corpus_category,
    d.referenced_period, d.source_file, d.page_count, d.printed_page_summary,
    d.r2_pdf_key IS NOT NULL AS has_pdf, d.created_at, d.updated_at
"""


def list_documents(conn: psycopg.Connection) -> list[dict]:
    """Todos los documentos, por DOC_ID (DOC-064 antes que DOC-1000)."""
    with conn.cursor(row_factory=dict_row) as cur:
        return cur.execute(
            f"SELECT {_SUMMARY_COLUMNS} FROM documents d "
            "ORDER BY length(d.doc_id), d.doc_id"
        ).fetchall()


def get_document(conn: psycopg.Connection, doc_id: str) -> dict | None:
    """Ficha de un documento, con sus fragmentos y las páginas impresas por verificar."""
    with conn.cursor(row_factory=dict_row) as cur:
        doc = cur.execute(
            f"SELECT d.id, {_SUMMARY_COLUMNS}, d.matrix_extra, d.processor_version, d.schema_version "
            "FROM documents d WHERE d.doc_id = %s",
            (normalize_doc_id(doc_id),),
        ).fetchone()
        if doc is None:
            return None
        internal_id = doc.pop("id")
        doc["chunk_count"] = cur.execute(
            "SELECT count(*) AS n FROM chunks WHERE document_id = %s", (internal_id,)
        ).fetchone()["n"]
        doc["pages_to_review"] = cur.execute(
            "SELECT pdf_page, printed_page, printed_confidence AS confidence, printed_raw AS raw "
            "FROM pages WHERE document_id = %s AND printed_needs_review ORDER BY pdf_page",
            (internal_id,),
        ).fetchall()
    return doc


# --- Ficha del documento (CLAUDE.md §20) -----------------------------------------------------------

# Campos de la ficha que se llenan al subir y se editan desde la web, con su nombre y su largo máximo.
FORM_FIELDS: dict[str, tuple[str, int]] = {
    "title": ("título", 1000),
    "authors": ("autores", 500),
    "year_period": ("año o período", 100),
    "institution": ("institución", 500),
}


class FormError(ValueError):
    """Ficha con un campo desconocido, de otro tipo o demasiado largo (mensaje en español)."""


def clean_form(raw: object) -> dict[str, str | None]:
    """Valida la ficha: solo los campos de ``FORM_FIELDS``, como texto, sin espacios en los bordes.
    Un texto vacío queda como ``None`` (borra el campo)."""
    if not isinstance(raw, dict):
        raise FormError("La ficha debe ser un objeto con los campos del documento.")
    unknown = sorted(set(raw) - set(FORM_FIELDS))
    if unknown:
        raise FormError(f"La ficha tiene campos que no existen: {', '.join(unknown)}.")
    clean: dict[str, str | None] = {}
    for field, (label, limit) in FORM_FIELDS.items():
        if field not in raw:
            continue
        value = raw[field]
        if value is not None and not isinstance(value, str):
            raise FormError(f"El campo {label} debe ser texto.")
        value = (value or "").strip()
        if len(value) > limit:
            raise FormError(f"El campo {label} tiene {len(value)} caracteres; el máximo es {limit}.")
        clean[field] = value or None
    return clean


def update_form(conn: psycopg.Connection, doc_id: str, values: dict[str, str | None]) -> list[str] | None:
    """Guarda la ficha ya validada. Devuelve los campos que cambiaron (en el orden de ``FORM_FIELDS``),
    o ``None`` si el documento no existe."""
    columns = [f for f in FORM_FIELDS if f in values]
    with conn.cursor(row_factory=dict_row) as cur:
        current = cur.execute(
            f"SELECT {', '.join(['id', *FORM_FIELDS])} FROM documents WHERE doc_id = %s FOR UPDATE",
            (normalize_doc_id(doc_id),),
        ).fetchone()
        if current is None:
            return None
        changed = [f for f in columns if current[f] != values[f]]
        if changed:
            cur.execute(
                f"UPDATE documents SET {', '.join(f'{f} = %({f})s' for f in changed)} WHERE id = %(id)s",
                {**{f: values[f] for f in changed}, "id": current["id"]},
            )
    return changed
