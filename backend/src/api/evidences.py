"""Evidencias (hoja 09): guardar, editar, descartar y restaurar, con quién (Paso 4, tarea 1).

- **Página exacta del extracto (R2).** El investigador marca en un fragmento el trozo que cita;
  aquí se comprueba que el trozo está en el fragmento y se calculan **sus** páginas (con
  ``page_spans``), no las de todo el fragmento. Una página inferida, sin número o por verificar
  se guarda con su confianza y nunca como segura.
- **Desde el verificador.** Una cita escrita a mano se busca con ``verify``; solo se guarda si
  tiene una aparición de 75 % o más en ese documento, con las páginas de la aparición elegida.
- **Edición.** Todos los campos salvo cita, DOC_ID y páginas (la base también lo impide, 0013).
- **Quién.** Guardar, editar, descartar y restaurar quedan en ``admin.audit_log``; descartar y
  restaurar, además, en ``evidence_events`` con quién. El registro no guarda la cita ni el motivo.

Las funciones no confirman la transacción (lo hace quien llama).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Mapping, Sequence

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

from .auth.accounts import record
from .library import normalize_doc_id
from .search.pages import PageRef, page_label, pages_label, segment_regions
from .search.verify import MATCH_THRESHOLD, verify

# --- Listas de la hoja 12 (las mismas que los CHECK de 0004) -----------------------------------
EVIDENCE_STATUS = ("ED", "ES", "EC", "IR", "HP", "EN", "NA")
PRIMARY_SOURCE = ("No", "Parcial", "Sí")
VERIFICATION_STATUS = ("Pendiente", "Verificada", "Contrastada", "Refutada", "Requiere fuente primaria")
SUPPORT_STRENGTH = ("E1 — Directa", "E2 — Convergente", "E3 — Inferencia relacional", "E4 — Hipótesis abierta")

# Campos que elige el investigador (al guardar y al editar), con su nombre en la hoja 09.
EDITABLE = {
    "registered_on": "Fecha de registro",
    "evidence_status": "Estatuto de evidencia",
    "primary_source_consulted": "Fuente primaria consultada",
    "claim": "Afirmación que sustenta u objeta",
    "theory_code": "Código teórico relacionado",
    "hypothesis": "Hipótesis relacionada",
    "contrast_doc_id": "DOC_ID de contraste",
    "verification_status": "Estatus de verificación",
    "support_strength": "Fuerza de sustentación",
    "epistemic_risk": "Riesgo epistemológico",
    "locator": "Localizador / URL / archivo",
    "notes": "Observaciones",
}
# Trazabilidad y estado: se llenan solos y no se editan.
LOCKED = {
    "evid_id": "EVID_ID",
    "doc_id": "DOC_ID",
    "document_id": "DOC_ID",
    "quote": "Cita / extracto probatorio",
    "page_locator": "Página / párrafo",
    "pdf_page_start": "páginas",
    "pdf_page_end": "páginas",
    "printed_page_start": "páginas",
    "printed_page_end": "páginas",
    "printed_confidence_start": "páginas",
    "printed_confidence_end": "páginas",
    "printed_needs_review": "páginas",
    "chunk_id": "fragmento de origen",
    "verifier_passage": "traza del verificador",
    "verifier_similarity": "traza del verificador",
    "exported_at": "fecha de exportación",
    "discarded_at": "descarte",
    "discard_reason": "descarte",
    "created_at": "fecha de creación",
    "updated_at": "fecha de modificación",
}
_DOC_ID = re.compile(r"^DOC-[0-9]{3,}$")
MAX_FIELD_CHARS = 20_000
_TODAY = "(now() AT TIME ZONE 'America/Bogota')::date"  # fecha de Colombia, no la del servidor


class EvidenceError(ValueError):
    """Dato o acción no válidos; el mensaje, en español, se muestra al investigador."""


class EvidenceNotFound(LookupError):
    pass


@dataclass(frozen=True)
class Actor:
    """Quién hace la acción. También sirve el ``Principal`` de la API (mismos atributos)."""

    user_id: int
    username: str


@dataclass(frozen=True)
class Excerpt:
    start: int
    end: int
    text: str  # el texto del fragmento, tal cual
    pages: tuple[PageRef, ...]
    exact_pages: bool  # False si no se pudo ubicar en sus páginas (se dan todas las del fragmento)


@dataclass(frozen=True)
class HistoryEntry:
    action: str  # saved, edited, discarded, restored
    username: str | None
    at: datetime
    detail: str | None  # campos editados, motivo del descarte o nota de la restauración


@dataclass(frozen=True)
class Evidence:
    evid_id: str
    doc_id: str
    source_file: str
    title: str | None
    registered_on: date
    evidence_status: str | None
    primary_source_consulted: str | None
    quote: str
    page_locator: str | None
    claim: str | None
    theory_code: str | None
    hypothesis: str | None
    contrast_doc_id: str | None
    verification_status: str
    support_strength: str | None
    epistemic_risk: str | None
    locator: str | None
    notes: str | None
    chunk_id: int | None
    pdf_page_start: int | None
    pdf_page_end: int | None
    printed_page_start: str | None
    printed_page_end: str | None
    printed_confidence_start: str | None
    printed_confidence_end: str | None
    printed_needs_review: bool
    exported_at: datetime | None
    discarded_at: datetime | None
    discard_reason: str | None
    created_at: datetime
    updated_at: datetime
    # Desde el verificador: el pasaje real que encontró y su parecido (0–100); vacíos si se
    # guardó desde un fragmento.
    verifier_passage: str | None = None
    verifier_similarity: float | None = None
    history: tuple[HistoryEntry, ...] | None = None
    # Páginas del PDF con «OCR por verificar» al guardarla (del historial); vacía si no había ninguna.
    ocr_review_pages: tuple[int, ...] | None = None

    @property
    def pages(self) -> tuple[PageRef, ...]:
        """Página inicial y final (una sola si coinciden), con su confianza al guardar."""
        if self.pdf_page_start is None:
            return ()
        first = PageRef(self.pdf_page_start, self.printed_page_start, self.printed_confidence_start or "none",
                        self.printed_needs_review)  # fmt: skip
        if self.pdf_page_end in (None, self.pdf_page_start):
            return (first,)
        last = PageRef(self.pdf_page_end, self.printed_page_end, self.printed_confidence_end or "none",
                       self.printed_needs_review)  # fmt: skip
        return (first, last)


@dataclass(frozen=True)
class Located:
    """Dónde está un trozo marcado en un fragmento, sin guardar nada."""

    excerpt: Excerpt
    page_label: str  # lo que irá en «Página / párrafo»
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class EvidenceResult:
    evidence: Evidence
    warnings: tuple[str, ...] = ()
    changed: tuple[str, ...] = ()  # campos editados
    similarity: float | None = None  # solo al guardar desde el verificador (0–100)


# --- Página exacta del extracto -------------------------------------------------------------


def locate_excerpt(
    chunk_text: str,
    pages: Sequence[tuple[PageRef, str]],
    excerpt: str,
    start_hint: int | None = None,
) -> Excerpt:
    """Ubica ``excerpt`` en el fragmento y da sus páginas.

    ``pages``: cada página del fragmento con el texto de su tramo, en orden. Los espacios del
    extracto no cuentan (la selección del navegador cambia saltos de línea y espacios); todo lo
    demás sí. Si aparece varias veces en páginas distintas, ``start_hint`` (posición en el
    fragmento) elige la más cercana.
    """
    words = excerpt.split()
    if not words:
        raise EvidenceError("El extracto está vacío: marca en el fragmento el trozo que citas.")
    pattern = re.compile(r"\s+".join(re.escape(w) for w in words))
    found = [m.span() for m in pattern.finditer(chunk_text)]
    if not found:
        raise EvidenceError("El extracto no está en el fragmento: márcalo dentro del texto del fragmento.")

    refs = [p for p, _ in pages]
    try:
        regions = segment_regions(chunk_text, [seg for _, seg in pages])
    except ValueError:
        regions = None

    def pages_of(span: tuple[int, int]) -> tuple[PageRef, ...]:
        if regions is None:
            return tuple(refs)
        start, end = span
        first = _region_index(regions, start)
        last = _region_index(regions, end - 1)
        return tuple(refs[first : last + 1])

    if start_hint is not None:
        span = min(found, key=lambda s: (abs(s[0] - start_hint), s[0]))
    else:
        distinct = {pages_of(s) for s in found}
        if len(distinct) > 1:
            raise EvidenceError(
                f"El extracto aparece {len(found)} veces en el fragmento, en páginas distintas: "
                "márcalo de nuevo en el lugar que citas."
            )
        span = found[0]
    return Excerpt(span[0], span[1], chunk_text[span[0] : span[1]], pages_of(span), regions is not None)


def _region_index(regions: Sequence[tuple[int, int]], pos: int) -> int:
    for i, (a, b) in enumerate(regions):
        if a <= pos < b:
            return i
    return len(regions) - 1


# --- Validación de los campos ---------------------------------------------------------------


def _clean_fields(conn: psycopg.Connection, fields: Mapping[str, Any] | None, *, editing: bool) -> dict:
    out: dict[str, Any] = {}
    for name, value in (fields or {}).items():
        if name in LOCKED:
            label = LOCKED[name]
            if editing:
                raise EvidenceError(
                    f"«{label}» no se edita (trazabilidad): si está mal, descarta la evidencia y guarda otra."
                )
            raise EvidenceError(f"«{label}» se llena solo: no se elige a mano.")
        if name not in EDITABLE:
            raise EvidenceError(f"Campo desconocido: «{name}».")
        out[name] = _clean_value(conn, name, value)
    if "verification_status" in out and out["verification_status"] is None:
        if editing:
            raise EvidenceError(f"«{EDITABLE['verification_status']}» no puede quedar vacío.")
        del out["verification_status"]  # al guardar, la base pone "Pendiente"
    return out


def _clean_value(conn: psycopg.Connection, name: str, value: Any) -> Any:
    label = EDITABLE[name]
    if value is None:
        return None
    if name == "registered_on" and isinstance(value, date):
        return value
    if not isinstance(value, str):
        raise EvidenceError(f"«{label}» debe ser texto.")
    value = value.strip()
    if len(value) > MAX_FIELD_CHARS:
        raise EvidenceError(f"«{label}» es demasiado largo (máximo {MAX_FIELD_CHARS:,} caracteres).".replace(",", "."))
    if not value:
        if name == "registered_on":
            raise EvidenceError(f"«{label}» no puede quedar vacía.")
        return None
    fixed = {
        "evidence_status": EVIDENCE_STATUS,
        "primary_source_consulted": PRIMARY_SOURCE,
        "verification_status": VERIFICATION_STATUS,
        "support_strength": SUPPORT_STRENGTH,
    }
    if name in fixed and value not in fixed[name]:
        raise EvidenceError(f"«{label}»: «{value}» no está en la lista de la matriz.")
    tables = {
        "theory_code": "SELECT 1 FROM theory_codes WHERE code = %s",
        "epistemic_risk": "SELECT 1 FROM epistemic_risks WHERE value = %s",
        "hypothesis": "SELECT 1 FROM hypotheses WHERE code = %s",
    }
    if name in tables and conn.execute(tables[name], (value,)).fetchone() is None:
        raise EvidenceError(f"«{label}»: «{value}» no está en la lista de la matriz.")
    if name == "contrast_doc_id":
        value = normalize_doc_id(value)
        if not _DOC_ID.match(value):
            raise EvidenceError(f"«{label}»: «{value}» no tiene el formato DOC-NNN.")
    if name == "registered_on":
        try:
            return date.fromisoformat(value)
        except ValueError:
            raise EvidenceError(f"«{label}»: usa el formato AAAA-MM-DD.") from None
    return value


# --- Listas para el formulario ---------------------------------------------------------------


def lists(conn: psycopg.Connection) -> dict:
    """Valores que se eligen en el formulario, en el orden de la matriz.

    Los textos de cada código (hoja 02) son solo para leer: no se sugiere ni se comprueba nada.
    """
    with conn.cursor(row_factory=dict_row) as cur:
        codes = cur.execute(
            "SELECT code, category, operational_definition, minimum_evidence, code_when, do_not_code_when, "
            "error_prohibition, allowed_statuses FROM theory_codes ORDER BY position, code"
        ).fetchall()
        statuses = cur.execute(
            "SELECT code, category, parent_code FROM evidence_statuses ORDER BY position, code"
        ).fetchall()
        hypotheses = cur.execute(
            "SELECT code, label FROM hypotheses ORDER BY code = 'HP-G' DESC, code"
        ).fetchall()
    risks = [v for (v,) in conn.execute("SELECT value FROM epistemic_risks ORDER BY position, value")]
    return {
        "evidence_status": list(EVIDENCE_STATUS),
        "primary_source_consulted": list(PRIMARY_SOURCE),
        "verification_status": list(VERIFICATION_STATUS),
        "support_strength": list(SUPPORT_STRENGTH),
        "hypotheses": hypotheses,
        "epistemic_risks": risks,
        "theory_codes": codes,
        "evidence_statuses": [
            {"code": r["code"], "label": _status_label(r["category"]), "parent_code": r["parent_code"]}
            for r in statuses
        ],
        "fields": dict(EDITABLE),
    }


def _status_label(category: str) -> str:
    """«Subtipo de EC: convergente temporal» → «Convergente temporal» (el código ya dice de cuál)."""
    label = re.sub(r"^Subtipo de [A-Z]+\s*:\s*", "", category.strip())
    return label[:1].upper() + label[1:]


# --- Guardar --------------------------------------------------------------------------------


def locate_in_chunk(
    conn: psycopg.Connection, chunk_id: int, excerpt: str, *, start_hint: int | None = None
) -> Located:
    """Ubica el trozo marcado en el fragmento y da sus páginas y avisos, sin guardar nada.

    Es exactamente lo que haría ``save_from_chunk``: la página que se ve antes de guardar es la
    que se guarda. No gasta EVID_ID ni escribe en el registro.
    """
    found, *_ = _locate(conn, chunk_id, excerpt, start_hint)
    return Located(found, pages_label(found.pages), tuple(_excerpt_warnings(found)))


def _percent(value: float) -> str:
    """Parecido con un decimal y coma, como en la interfaz: 93.04 → «93,0 %»."""
    return f"{value:.1f}".replace(".", ",") + " %"


def _excerpt_warnings(found: Excerpt) -> list[str]:
    warnings = list(_page_warnings(found.pages))
    if not found.exact_pages:
        warnings.append("No se pudo ubicar el extracto dentro de sus páginas: se guardan todas las del fragmento.")
    return warnings


def _locate(conn: psycopg.Connection, chunk_id: int, excerpt: str, start_hint: int | None):
    row = conn.execute(
        "SELECT c.text, c.document_id, d.doc_id, d.source_file FROM chunks c "
        "JOIN documents d ON d.id = c.document_id WHERE c.id = %s",
        (chunk_id,),
    ).fetchone()
    if row is None:
        raise EvidenceNotFound("Ese fragmento ya no existe (quizá se reprocesó el documento): busca de nuevo.")
    text, document_id, doc_id, source_file = row
    pages = [
        (PageRef(pdf, printed, conf, review, raw, ocr_review), segment)
        for pdf, segment, printed, conf, review, raw, ocr_review in conn.execute(
            """
            SELECT p.pdf_page,
                   substr(p.clean_text, (s.span->>'char_start')::integer + 1,
                          (s.span->>'char_end')::integer - (s.span->>'char_start')::integer),
                   p.printed_page, p.printed_confidence, p.printed_needs_review, p.printed_raw,
                   p.ocr_needs_review
            FROM chunks c
            CROSS JOIN LATERAL jsonb_array_elements(c.page_spans) WITH ORDINALITY AS s(span, ord)
            JOIN pages p ON p.document_id = c.document_id AND p.pdf_page = (s.span->>'pdf_page')::integer
            WHERE c.id = %s ORDER BY s.ord
            """,
            (chunk_id,),
        )
    ]
    return locate_excerpt(text, pages, excerpt, start_hint), document_id, doc_id, source_file


def save_from_chunk(
    conn: psycopg.Connection,
    actor: Actor,
    chunk_id: int,
    excerpt: str,
    fields: Mapping[str, Any] | None = None,
    *,
    start_hint: int | None = None,
) -> EvidenceResult:
    """Guarda el extracto marcado en un fragmento, con sus páginas exactas."""
    found, document_id, doc_id, source_file = _locate(conn, chunk_id, excerpt, start_hint)
    clean = _clean_fields(conn, fields, editing=False)
    warnings = _excerpt_warnings(found)
    evid_id = _insert(conn, document_id, found.text, found.pages, source_file, chunk_id, clean)
    detail = {"evid_id": evid_id, "doc_id": doc_id, "source": "chunk"} | _ocr_review_detail(found.pages)
    record(conn, "evidence_saved", actor.username, user_id=actor.user_id, detail=detail)
    return EvidenceResult(get_evidence(conn, evid_id), tuple(warnings))


def save_from_quote(
    conn: psycopg.Connection,
    actor: Actor,
    doc_id: str,
    quote: str,
    pdf_page: int,
    fields: Mapping[str, Any] | None = None,
) -> EvidenceResult:
    """Guarda una cita escrita a mano, tras verificarla en ``doc_id``.

    ``pdf_page`` es la página del PDF donde empieza la aparición elegida en el verificador.
    """
    doc_id = normalize_doc_id(doc_id)
    doc = conn.execute("SELECT id, source_file FROM documents WHERE doc_id = %s", (doc_id,)).fetchone()
    if doc is None:
        raise EvidenceNotFound(f"No hay ningún documento cargado con el DOC_ID {doc_id}.")
    document_id, source_file = doc
    clean = _clean_fields(conn, fields, editing=False)
    try:
        result = verify(conn, quote, doc_ids=[doc_id])
    except ValueError as exc:
        raise EvidenceError(str(exc)) from None
    matches = [m for m in result.matches if m.doc_id == doc_id]
    if not matches:
        raise EvidenceError(
            f"Cita no encontrada: no verificada (parecido {result.similarity:.1f} %). "
            "No se guarda: una evidencia debe poder rastrearse a su página."
        )
    chosen = next((m for m in matches if m.pages and m.pages[0].pdf_page == pdf_page), None)
    if chosen is None:
        raise EvidenceError(
            f"La cita no tiene una aparición que empiece en la PDF {pdf_page}: "
            "elige una de las apariciones que dio el verificador."
        )
    similarity = round(chosen.similarity, 1)
    warnings = []
    if chosen.similarity < MATCH_THRESHOLD:
        warnings.append(
            f"La cita coincide en un {_percent(similarity)} con el pasaje del documento: "
            "revisar en el PDF antes de usarla."
        )
    warnings.extend(_page_warnings(chosen.pages))
    trace = {"verifier_passage": chosen.passage, "verifier_similarity": similarity}
    evid_id = _insert(conn, document_id, quote.strip(), chosen.pages, source_file, None, clean, trace)
    detail = {"evid_id": evid_id, "doc_id": doc_id, "source": "verifier", "similarity": similarity}
    record(conn, "evidence_saved", actor.username, user_id=actor.user_id,
           detail=detail | _ocr_review_detail(chosen.pages))  # fmt: skip
    return EvidenceResult(get_evidence(conn, evid_id), tuple(warnings), similarity=similarity)


def _ocr_review_detail(pages: Sequence[PageRef]) -> dict:
    """Marca «OCR por verificar» para el registro: solo si alguna página la tiene; si no, nada."""
    marked = [p.pdf_page for p in pages if p.ocr_review]
    return {"ocr_review_pages": marked} if marked else {}


def ocr_review_note(pages: Sequence[int]) -> str:
    return f"Guardada desde una página con OCR por verificar (PDF {', '.join(str(n) for n in pages)})"


def _page_warnings(pages: Sequence[PageRef]) -> list[str]:
    warnings = []
    doubtful = [p for p in pages if not p.is_sure]
    if doubtful:
        labels = "; ".join(page_label(p) for p in doubtful)
        warnings.append(f"Página dudosa ({labels}): compruébala en el PDF antes de citarla.")
    scanned = [str(p.pdf_page) for p in pages if p.ocr_review]
    if scanned:
        warnings.append(
            f"OCR por verificar (PDF {', '.join(scanned)}): el OCR dejó líneas sin leer en esa página. "
            "Compara el extracto con la imagen del PDF antes de citarlo."
        )
    return warnings


def _insert(
    conn: psycopg.Connection,
    document_id: int,
    quote: str,
    pages: Sequence[PageRef],
    source_file: str,
    chunk_id: int | None,
    fields: Mapping[str, Any],
    trace: Mapping[str, Any] | None = None,
) -> str:
    first, last = pages[0], pages[-1]
    pdf = f"PDF p. {first.pdf_page}" if first.pdf_page == last.pdf_page else f"PDF pp. {first.pdf_page}–{last.pdf_page}"
    values: dict[str, Any] = {
        "document_id": document_id,
        "quote": quote,
        "page_locator": pages_label(pages),
        "locator": f"{source_file}, {pdf}",
        "chunk_id": chunk_id,
        "pdf_page_start": first.pdf_page,
        "pdf_page_end": last.pdf_page,
        "printed_page_start": first.printed_page,
        "printed_page_end": last.printed_page,
        "printed_confidence_start": first.confidence,
        "printed_confidence_end": last.confidence,
        "printed_needs_review": any(p.needs_review for p in pages),
    }
    values.update(trace or {})
    values.update(fields)
    columns = list(values)
    params = [values[c] for c in columns]
    placeholders = [sql.Placeholder()] * len(columns)
    if "registered_on" not in values:
        columns.append("registered_on")
        placeholders.append(sql.SQL(_TODAY))
    query = sql.SQL("INSERT INTO evidences ({}) VALUES ({}) RETURNING evid_id").format(
        sql.SQL(", ").join(map(sql.Identifier, columns)), sql.SQL(", ").join(placeholders)
    )
    return conn.execute(query, params).fetchone()[0]


# --- Consultar ------------------------------------------------------------------------------

_SELECT = """
    SELECT e.evid_id, d.doc_id, d.source_file, d.title, e.registered_on, e.evidence_status,
           e.primary_source_consulted, e.quote, e.page_locator, e.claim, e.theory_code, e.hypothesis,
           e.contrast_doc_id, e.verification_status, e.support_strength, e.epistemic_risk, e.locator,
           e.notes, e.chunk_id, e.pdf_page_start, e.pdf_page_end, e.printed_page_start,
           e.printed_page_end, e.printed_confidence_start, e.printed_confidence_end,
           e.printed_needs_review, e.exported_at, e.discarded_at, e.discard_reason, e.created_at,
           e.updated_at, e.verifier_passage, e.verifier_similarity::float AS verifier_similarity
    FROM evidences e JOIN documents d ON d.id = e.document_id
"""


def _normalize_evid_id(evid_id: str) -> str:
    return evid_id.strip().upper()


def get_evidence(conn: psycopg.Connection, evid_id: str, *, with_history: bool = False) -> Evidence:
    evid_id = _normalize_evid_id(evid_id)
    with conn.cursor(row_factory=dict_row) as cur:
        row = cur.execute(_SELECT + " WHERE e.evid_id = %s", (evid_id,)).fetchone()
    if row is None:
        raise EvidenceNotFound(f"No existe la evidencia {evid_id}.")
    if with_history:
        row["history"], row["ocr_review_pages"] = _history(conn, evid_id)
    return Evidence(**row)


def list_evidences(
    conn: psycopg.Connection, *, include_discarded: bool = False, doc_id: str | None = None
) -> list[Evidence]:
    """Evidencias en el orden en que se guardaron; sin las descartadas, salvo que se pidan."""
    where, params = [], []
    if not include_discarded:
        where.append("e.discarded_at IS NULL")
    if doc_id:
        where.append("d.doc_id = %s")
        params.append(normalize_doc_id(doc_id))
    clause = (" WHERE " + " AND ".join(where)) if where else ""
    with conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute(_SELECT + clause + " ORDER BY e.id", params).fetchall()
    return [Evidence(**r) for r in rows]


def _history(conn: psycopg.Connection, evid_id: str) -> tuple[tuple[HistoryEntry, ...], tuple[int, ...]]:
    """Historial y páginas con «OCR por verificar» al guardarla."""
    entries = []
    ocr_pages: tuple[int, ...] = ()
    for action, username, at, detail in conn.execute(
        "SELECT action, username, at, detail FROM admin.audit_log "
        "WHERE action IN ('evidence_saved', 'evidence_edited') AND detail->>'evid_id' = %s ORDER BY id",
        (evid_id,),
    ):
        if action == "evidence_saved":
            ocr_pages = tuple(detail.get("ocr_review_pages") or ())
            entries.append(HistoryEntry("saved", username, at, ocr_review_note(ocr_pages) if ocr_pages else None))
        else:
            entries.append(HistoryEntry("edited", username, at, ", ".join(detail.get("fields", []))))
    for action, username, at, reason in conn.execute(
        "SELECT ev.action, ev.username, ev.occurred_at, ev.reason FROM evidence_events ev "
        "JOIN evidences e ON e.id = ev.evidence_id WHERE e.evid_id = %s ORDER BY ev.id",
        (evid_id,),
    ):
        entries.append(HistoryEntry("discarded" if action == "discard" else "restored", username, at, reason))
    return tuple(sorted(entries, key=lambda h: h.at)), ocr_pages


# --- Editar, descartar y restaurar ----------------------------------------------------------


def _current(conn: psycopg.Connection, evid_id: str) -> dict:
    with conn.cursor(row_factory=dict_row) as cur:
        row = cur.execute(
            "SELECT * FROM evidences WHERE evid_id = %s FOR UPDATE", (evid_id,)
        ).fetchone()
    if row is None:
        raise EvidenceNotFound(f"No existe la evidencia {evid_id}.")
    return row


def update_evidence(
    conn: psycopg.Connection, actor: Actor, evid_id: str, changes: Mapping[str, Any]
) -> EvidenceResult:
    """Cambia los campos que elige el investigador; nunca cita, DOC_ID ni páginas."""
    evid_id = _normalize_evid_id(evid_id)
    current = _current(conn, evid_id)
    if current["discarded_at"] is not None:
        raise EvidenceError(f"{evid_id} está descartada: restáurala antes de editarla.")
    clean = _clean_fields(conn, changes, editing=True)
    changed = sorted(name for name, value in clean.items() if current[name] != value)
    if not changed:
        return EvidenceResult(get_evidence(conn, evid_id))
    query = sql.SQL("UPDATE evidences SET {} WHERE id = %s").format(
        sql.SQL(", ").join(sql.SQL("{} = %s").format(sql.Identifier(n)) for n in changed)
    )
    conn.execute(query, [clean[n] for n in changed] + [current["id"]])
    record(conn, "evidence_edited", actor.username, user_id=actor.user_id,
           detail={"evid_id": evid_id, "fields": changed})  # fmt: skip
    warnings = ()
    if current["exported_at"] is not None:
        warnings = (f"{evid_id} cambió después de exportarse: actualiza esa fila en tu matriz",)
    return EvidenceResult(get_evidence(conn, evid_id), warnings, tuple(changed))


def discard(conn: psycopg.Connection, actor: Actor, evid_id: str, reason: str) -> EvidenceResult:
    evid_id = _normalize_evid_id(evid_id)
    reason = (reason or "").strip()
    if not reason:
        raise EvidenceError(f"Para descartar {evid_id} hay que indicar el motivo.")
    current = _current(conn, evid_id)
    if current["discarded_at"] is not None:
        since = current["discarded_at"].date().isoformat()
        raise EvidenceError(f"{evid_id} ya está descartada (desde el {since}).")
    conn.execute("SELECT discard_evidence(%s, %s, %s, %s)", (evid_id, reason, actor.user_id, actor.username))
    record(conn, "evidence_discarded", actor.username, user_id=actor.user_id, detail={"evid_id": evid_id})
    warnings = ()
    if current["exported_at"] is not None:
        warnings = (f"{evid_id} fue descartada: actualiza esa fila en tu matriz",)
    return EvidenceResult(get_evidence(conn, evid_id), warnings)


def restore(conn: psycopg.Connection, actor: Actor, evid_id: str, note: str | None = None) -> EvidenceResult:
    evid_id = _normalize_evid_id(evid_id)
    current = _current(conn, evid_id)
    if current["discarded_at"] is None:
        raise EvidenceError(f"{evid_id} no está descartada.")
    conn.execute("SELECT restore_evidence(%s, %s, %s, %s)", (evid_id, note, actor.user_id, actor.username))
    record(conn, "evidence_restored", actor.username, user_id=actor.user_id, detail={"evid_id": evid_id})
    warnings = ()
    if current["exported_at"] is not None:
        warnings = (f"{evid_id} fue restaurada: actualiza esa fila en tu matriz",)
    return EvidenceResult(get_evidence(conn, evid_id), warnings)
