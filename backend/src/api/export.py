"""Exportar a la matriz (Paso 5, CLAUDE.md §23).

Genera un **.xlsx aparte**, nunca la matriz: un libro nuevo en memoria con las filas para pegar en
las hojas 01 y 09 de la matriz del investigador con *Pegado especial → Valores + Saltar blancos*.

- La columna C de la hoja 09 («Documento») es una fórmula de la matriz: aquí va **sin valor**, igual
  que todo campo sin dato (nunca ``""``), para que «Saltar blancos» no pise nada.
- Las fechas van como fecha real; los textos que empiezan con ``=``, ``-``, ``+`` o ``@`` se guardan
  como texto (tipo cadena y prefijo de comilla), nunca como fórmula.
- **Exportada solo al confirmar** («Ya las pegué en mi matriz»): descargar no marca nada. Lo que
  viaja de la pantalla al archivo y a la confirmación es una lista con el ``updated_at`` de cada
  elemento; solo se marca lo que no cambió desde entonces.

Las funciones no confirman la transacción (lo hace quien llama).
"""

from __future__ import annotations

import io
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

import psycopg
from psycopg.rows import dict_row

from . import evidences as ev
from .auth.accounts import record

SHEET_HOWTO = "Cómo pegar"
SHEET_01 = "Para la hoja 01"
SHEET_09_NEW = "Para la hoja 09 (nuevas)"
SHEET_09_CHANGED = "Para la hoja 09 (cambiaron)"
SHEET_DISCARDED = "Descartadas"

# Encabezados de la fila 3 de la matriz (comprobados contra la matriz real en las pruebas).
SHEET09_HEADERS = (
    "EVID_ID", "DOC_ID", "Documento", "Fecha de registro", "Estatuto de evidencia",
    "Fuente primaria consultada", "Cita / extracto probatorio", "Página / párrafo",
    "Afirmación que sustenta u objeta", "Código teórico relacionado", "Hipótesis relacionada",
    "DOC_ID de contraste", "Estatus de verificación", "Fuerza de sustentación", "Riesgo epistemológico",
    "Localizador / URL / archivo", "Observaciones",
)  # fmt: skip
SHEET01_HEADERS = (
    "DOC_ID", "Categoría del corpus", "N° categoría", "Documento", "Autor(es) / institución",
    "AG_ID productor", "Año / período", "Tipo de fuente", "Organismo / institución / revista",
)  # fmt: skip

# Límites de la matriz (revisados el 30 dic. 2026): la fórmula de «Documento» de la hoja 09 llega
# hasta la fila 803 y su VLOOKUP busca el DOC_ID hasta la fila 500 de la hoja 01 (donde terminan
# también las listas desplegables de la hoja 01). Se avisa desde LIMIT_MARGIN filas antes.
FIRST_DATA_ROW = 4
SHEET09_LAST_FORMULA_ROW = 803
SHEET01_LOOKUP_LAST_ROW = 500
LIMIT_MARGIN = 50

_FORMULA_START = ("=", "-", "+", "@")


class ExportError(ValueError):
    """Dato o acción no válidos; el mensaje, en español, se muestra al investigador."""


class ExportChanged(ExportError):
    """Algo cambió desde que se abrió la pantalla: hay que actualizar la lista."""


@dataclass(frozen=True)
class DocumentForm:
    """Ficha de un documento nuevo para la hoja 01."""

    doc_id: str
    corpus_category: str | None
    title: str | None
    authors: str | None
    year_period: str | None
    source_type: str | None
    institution: str | None
    source_file: str
    updated_at: datetime


@dataclass(frozen=True)
class DiscardedRow:
    evid_id: str
    doc_id: str
    discarded_at: datetime
    discard_reason: str | None
    exported_at: datetime


@dataclass(frozen=True)
class Pending:
    documents: list[DocumentForm]
    new: list[ev.Evidence]
    changed: list[ev.Evidence]
    discarded: list[DiscardedRow]
    sheet09_last_row: int  # fila estimada de la última evidencia en la hoja 09
    sheet01_last_row: int  # fila estimada del último documento en la hoja 01
    warnings: list[str] = field(default_factory=list)

    @property
    def snapshot(self) -> dict:
        return {
            "evidences": [{"evid_id": e.evid_id, "updated_at": e.updated_at} for e in self.new + self.changed],
            "documents": [{"doc_id": d.doc_id, "updated_at": d.updated_at} for d in self.documents],
        }


@dataclass(frozen=True)
class ConfirmResult:
    evidences: list[str]
    documents: list[str]
    skipped: list[str]
    warnings: list[str]


@dataclass(frozen=True)
class AckResult:
    acknowledged: list[str]
    skipped: list[str]
    warnings: list[str]


# --- Celdas ---------------------------------------------------------------------------------


def _clean(value: Any) -> Any:
    """Sin dato → None (nunca ""); quita los caracteres de control que Excel no admite."""
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

    if value is None:
        return None
    if isinstance(value, str):
        value = ILLEGAL_CHARACTERS_RE.sub("", value)
        return value if value.strip() else None
    return value


def _put(ws, row: int, column: int, value: Any) -> None:
    value = _clean(value)
    if value is None:
        return  # la celda ni siquiera se crea
    cell = ws.cell(row=row, column=column)
    if isinstance(value, datetime):
        value = value.date()
    cell.value = value
    if isinstance(value, date):
        cell.number_format = "yyyy-mm-dd"
    elif isinstance(value, str) and value.startswith(_FORMULA_START):
        cell.data_type = "s"  # texto, nunca fórmula
        cell.quotePrefix = True


def evidence_values(e: ev.Evidence) -> list[Any]:
    """Columnas A–Q de la hoja 09; C («Documento», fórmula de la matriz) va sin valor."""
    return [
        e.evid_id, e.doc_id, None, e.registered_on, e.evidence_status, e.primary_source_consulted,
        e.quote, e.page_locator, e.claim, e.theory_code, e.hypothesis, e.contrast_doc_id,
        e.verification_status, e.support_strength, e.epistemic_risk, e.locator, e.notes,
    ]  # fmt: skip


def document_values(d: DocumentForm) -> list[Any]:
    """Columnas A–I de la hoja 01; «N° categoría» y «AG_ID productor» van sin valor."""
    return [d.doc_id, d.corpus_category, None, d.title, d.authors, None, d.year_period, d.source_type,
            d.institution]  # fmt: skip


def _table(wb, title: str, headers: Sequence[str], rows: Iterable[Sequence[Any]], widths: Mapping[int, int]):
    from openpyxl.styles import Font

    ws = wb.create_sheet(title)
    for column, header in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=column, value=header)
        cell.font = Font(bold=True)
    for row, values in enumerate(rows, start=2):
        for column, value in enumerate(values, start=1):
            _put(ws, row, column, value)
    ws.freeze_panes = "A2"
    for column in range(1, len(headers) + 1):
        letter = ws.cell(row=1, column=column).column_letter
        ws.column_dimensions[letter].width = widths.get(column, 18)
    return ws


def _count(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _howto_lines(documents: int, new: int, changed: int, discarded: int, warnings: Sequence[str]) -> list[str]:
    lines = [
        "Cómo pegar estas filas en tu matriz",
        "",
        f"Este archivo trae: {_count(documents, 'ficha', 'fichas')} para la hoja 01, "
        f"{_count(new, 'evidencia nueva', 'evidencias nuevas')} y "
        f"{_count(changed, 'evidencia que cambió', 'evidencias que cambiaron')} para la hoja 09, y "
        f"{_count(discarded, 'evidencia descartada', 'evidencias descartadas')} después de exportarse.",
        "Este archivo no es tu matriz: tu matriz no cambia hasta que pegas las filas.",
        "",
    ]
    if warnings:
        lines += ["Avisos:", *(f"• {w}" for w in warnings), ""]
    lines += [
        "1. Antes de empezar, haz una copia de seguridad de tu matriz.",
        "",
        "2. Pega primero la hoja 01 (si la pestaña «Para la hoja 01» tiene filas):",
        "   • En «Para la hoja 01», selecciona desde A2 hasta la columna I de la última fila y copia (Ctrl+C).",
        "   • En la hoja «01 Matriz Maestra» de tu matriz, haz clic en la columna A de la primera fila vacía.",
        "   • Usa Pegado especial (Ctrl+Alt+V), elige «Valores», marca «Saltar blancos» y pulsa Aceptar.",
        "   • En esas filas nuevas, arrastra la fórmula de «Avance de codificación (%)» (columna AP) "
        "desde la fila de arriba.",
        "   • Las columnas «N° categoría» y «AG_ID productor» van vacías: llénalas tú.",
        "",
        "3. Evidencias nuevas, en la hoja 09:",
        "   • En «Para la hoja 09 (nuevas)», selecciona desde A2 hasta la columna Q de la última fila y copia.",
        "   • En la hoja «09 Registro Evidencias», haz clic en la columna A de la primera fila vacía.",
        "   • Pegado especial (Ctrl+Alt+V) → «Valores» con «Saltar blancos» → Aceptar.",
        "   • La columna C («Documento») va vacía a propósito: la llena la fórmula de tu matriz.",
        "",
        "4. Evidencias que cambiaron, en la hoja 09:",
        "   • Para cada fila de «Para la hoja 09 (cambiaron)», busca su EVID_ID en la hoja 09 con Ctrl+B.",
        "   • Copia la fila del archivo (de A a Q) y pégala encima de esa fila con Pegado especial → "
        "«Valores» con «Saltar blancos».",
        "   • «Saltar blancos» no borra un campo que vaciaste en el sistema: si vaciaste alguno, bórralo a mano.",
        "",
        "5. Evidencias descartadas después de exportarse (pestaña «Descartadas»):",
        "   • Busca cada EVID_ID con Ctrl+B y decide qué hacer con su fila (anotarlo en «Observaciones» o borrarla).",
        "   • Después, en el sistema, pulsa «Ya actualicé mi matriz».",
        "",
        "6. Al terminar, vuelve al sistema y pulsa «Ya las pegué en mi matriz». Solo entonces quedan "
        "marcadas como exportadas.",
    ]
    return lines


def build_workbook(
    *,
    documents: Sequence[DocumentForm],
    new: Sequence[ev.Evidence],
    changed: Sequence[ev.Evidence],
    discarded: Sequence[DiscardedRow],
    generated_on: date,
    warnings: Sequence[str] = (),
) -> bytes:
    """El .xlsx para pegar en la matriz, en memoria. Nunca abre ni guarda la matriz."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font

    wb = Workbook()
    howto = wb.active
    howto.title = SHEET_HOWTO
    for row, line in enumerate(_howto_lines(len(documents), len(new), len(changed), len(discarded), warnings), 1):
        _put(howto, row, 1, line)
    howto["A1"].font = Font(bold=True, size=13)
    _put(howto, len(howto["A"]) + 2, 1, f"Generado el {generated_on.isoformat()}.")
    howto.column_dimensions["A"].width = 120

    widths09 = {1: 11, 2: 10, 3: 14, 4: 12, 7: 60, 8: 22, 9: 40, 16: 30, 17: 40}
    _table(wb, SHEET_01, SHEET01_HEADERS, (document_values(d) for d in documents), {4: 50, 5: 30, 9: 30})
    for title, rows in ((SHEET_09_NEW, new), (SHEET_09_CHANGED, changed)):
        ws = _table(wb, title, SHEET09_HEADERS, (evidence_values(e) for e in rows), widths09)
        for cell in ws["G"][1:]:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    _table(
        wb, SHEET_DISCARDED, ("EVID_ID", "DOC_ID", "Descartada el", "Motivo del descarte", "Exportada el"),
        ((d.evid_id, d.doc_id, d.discarded_at, d.discard_reason, d.exported_at) for d in discarded),
        {3: 14, 4: 60, 5: 14},
    )  # fmt: skip

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


# --- Límites de la matriz --------------------------------------------------------------------


def limit_warnings(*, evid_last: int, doc_last: int) -> list[str]:
    """Avisos si la hoja 09 o la 01 se acercan a sus límites (filas estimadas: número + 3)."""
    out = []
    row09 = evid_last + FIRST_DATA_ROW - 1
    if row09 > SHEET09_LAST_FORMULA_ROW:
        out.append(
            f"Tu hoja 09 ya pasa de la fila {SHEET09_LAST_FORMULA_ROW} (llegaría a la fila {row09}, aprox.): "
            "la fórmula de «Documento» (columna C) solo llega hasta esa fila. Arrastra la fórmula de la "
            "columna C hacia abajo antes de pegar."
        )
    elif row09 >= SHEET09_LAST_FORMULA_ROW - LIMIT_MARGIN:
        out.append(
            f"Tu hoja 09 llegaría hasta la fila {row09}, aprox. La fórmula de «Documento» (columna C) solo "
            f"llega hasta la fila {SHEET09_LAST_FORMULA_ROW}: antes de pasar de ahí, arrastra la fórmula "
            "de la columna C hacia abajo."
        )
    row01 = doc_last + FIRST_DATA_ROW - 1
    if row01 > SHEET01_LOOKUP_LAST_ROW:
        out.append(
            f"Tu hoja 01 ya pasa de la fila {SHEET01_LOOKUP_LAST_ROW} (llegaría a la fila {row01}, aprox.): "
            "la columna «Documento» de la hoja 09 busca el DOC_ID solo hasta esa fila, y ahí terminan "
            "también las listas desplegables de la hoja 01. Amplía esos rangos en tu matriz."
        )
    elif row01 >= SHEET01_LOOKUP_LAST_ROW - LIMIT_MARGIN:
        out.append(
            f"Tu hoja 01 llegaría hasta la fila {row01}, aprox. La columna «Documento» de la hoja 09 busca "
            f"el DOC_ID solo hasta la fila {SHEET01_LOOKUP_LAST_ROW} de la hoja 01 (y ahí terminan sus "
            "listas desplegables): amplía esos rangos antes de pasar de esa fila."
        )
    return out


# --- Consultas -------------------------------------------------------------------------------


def _forms(conn: psycopg.Connection) -> list[DocumentForm]:
    with conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute(
            "SELECT doc_id, corpus_category, title, authors, year_period, source_type, institution, "
            "source_file, updated_at FROM documents WHERE doc_id_assigned AND form_exported_at IS NULL "
            "ORDER BY length(doc_id), doc_id"
        ).fetchall()
    return [DocumentForm(**r) for r in rows]


def _evidences(conn: psycopg.Connection, where: str) -> list[ev.Evidence]:
    with conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute(ev._SELECT + " WHERE " + where + " ORDER BY e.id").fetchall()
    return [ev.Evidence(**r) for r in rows]


_NEW = "e.discarded_at IS NULL AND e.exported_at IS NULL"
_CHANGED = "e.discarded_at IS NULL AND e.exported_at IS NOT NULL AND e.updated_at > e.exported_at"


def _discarded(conn: psycopg.Connection) -> list[DiscardedRow]:
    with conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute(
            "SELECT e.evid_id, d.doc_id, e.discarded_at, e.discard_reason, e.exported_at "
            "FROM evidences e JOIN documents d ON d.id = e.document_id "
            "WHERE e.discarded_at IS NOT NULL AND e.exported_at IS NOT NULL "
            "AND (e.discard_ack_at IS NULL OR e.discard_ack_at < e.discarded_at) ORDER BY e.id"
        ).fetchall()
    return [DiscardedRow(**r) for r in rows]


def pending(conn: psycopg.Connection) -> Pending:
    """Lo que falta pasar a la matriz, con los avisos."""
    counters = dict(conn.execute("SELECT kind, last_value FROM id_counters").fetchall())
    documents = _forms(conn)
    warnings = [
        f"{d.doc_id} no tiene título: su columna «Documento» de la hoja 01 iría vacía. "
        "Edita su ficha en «Mi biblioteca» antes de exportar."
        for d in documents
        if _clean(d.title) is None
    ]
    warnings += limit_warnings(evid_last=counters.get("EVID", 0), doc_last=counters.get("DOC", 0))
    return Pending(
        documents=documents,
        new=_evidences(conn, _NEW),
        changed=_evidences(conn, _CHANGED),
        discarded=_discarded(conn),
        sheet09_last_row=counters.get("EVID", 0) + FIRST_DATA_ROW - 1,
        sheet01_last_row=counters.get("DOC", 0) + FIRST_DATA_ROW - 1,
        warnings=warnings,
    )


def _wanted(snapshot: Mapping[str, Any], key: str, id_key: str) -> dict[str, datetime]:
    out: dict[str, datetime] = {}
    for item in snapshot.get(key) or ():
        out[str(item[id_key]).strip().upper()] = item["updated_at"]
    return out


def _changed_message(ids: Sequence[str]) -> str:
    shown = ", ".join(ids[:5]) + (f" y {len(ids) - 5} más" if len(ids) > 5 else "")
    return (f"Algo cambió desde que abriste esta pantalla ({shown}): actualiza la lista y vuelve a "
            "descargar el archivo.")  # fmt: skip


def export_file(conn: psycopg.Connection, actor: ev.Actor, snapshot: Mapping[str, Any], *, today: date) -> bytes:
    """El .xlsx con exactamente lo de ``snapshot``, si nada cambió. No marca nada como exportado."""
    wanted_e = _wanted(snapshot, "evidences", "evid_id")
    wanted_d = _wanted(snapshot, "documents", "doc_id")
    if not wanted_e and not wanted_d:
        raise ExportError("No hay nada para exportar.")
    now = pending(conn)
    current_e = {e.evid_id: e for e in now.new + now.changed}
    current_d = {d.doc_id: d for d in now.documents}
    stale = [i for i, at in wanted_e.items() if i not in current_e or current_e[i].updated_at != at]
    stale += [i for i, at in wanted_d.items() if i not in current_d or current_d[i].updated_at != at]
    if stale:
        raise ExportChanged(_changed_message(stale))
    data = build_workbook(
        documents=[d for d in now.documents if d.doc_id in wanted_d],
        new=[e for e in now.new if e.evid_id in wanted_e],
        changed=[e for e in now.changed if e.evid_id in wanted_e],
        discarded=now.discarded,
        generated_on=today,
        warnings=now.warnings,
    )
    record(conn, "matrix_exported", actor.username, user_id=actor.user_id, detail={
        "evidencias": sorted(wanted_e), "fichas": sorted(wanted_d), "descartadas": len(now.discarded),
    })  # fmt: skip
    return data


def confirm(conn: psycopg.Connection, actor: ev.Actor, snapshot: Mapping[str, Any]) -> ConfirmResult:
    """«Ya las pegué en mi matriz»: marca como exportado solo lo que no cambió desde la descarga."""
    wanted_e = _wanted(snapshot, "evidences", "evid_id")
    wanted_d = _wanted(snapshot, "documents", "doc_id")
    if not wanted_e and not wanted_d:
        raise ExportError("No hay nada para marcar.")
    marked_e, marked_d, skipped = [], [], []
    for evid_id, at in wanted_e.items():
        row = conn.execute(
            "UPDATE evidences SET exported_at = now() WHERE evid_id = %s AND updated_at = %s "
            "AND discarded_at IS NULL AND (exported_at IS NULL OR updated_at > exported_at) RETURNING evid_id",
            (evid_id, at),
        ).fetchone()
        (marked_e if row else skipped).append(evid_id)
    for doc_id, at in wanted_d.items():
        row = conn.execute(
            "UPDATE documents SET form_exported_at = now() WHERE doc_id = %s AND updated_at = %s "
            "AND doc_id_assigned AND form_exported_at IS NULL RETURNING doc_id",
            (doc_id, at),
        ).fetchone()
        (marked_d if row else skipped).append(doc_id)
    warnings = [
        f"{i} cambió después de descargar el archivo (o ya estaba marcada): no se marcó. Vuelve a exportarla."
        for i in skipped
    ]
    record(conn, "matrix_pasted", actor.username, user_id=actor.user_id, detail={
        "evidencias": marked_e, "fichas": marked_d, "sin_marcar": skipped,
    })  # fmt: skip
    return ConfirmResult(marked_e, marked_d, skipped, warnings)


def acknowledge_discards(conn: psycopg.Connection, actor: ev.Actor, items: Sequence[Mapping[str, Any]]) -> AckResult:
    """«Ya actualicé mi matriz» para las descartadas después de exportarse. Si una se vuelve a
    descartar después, el aviso vuelve (la fecha del descarte tiene que coincidir)."""
    if not items:
        raise ExportError("No hay descartadas para confirmar.")
    done, skipped = [], []
    for item in items:
        evid_id = str(item["evid_id"]).strip().upper()
        row = conn.execute(
            "UPDATE evidences SET discard_ack_at = clock_timestamp() WHERE evid_id = %s AND discarded_at = %s "
            "AND exported_at IS NOT NULL AND (discard_ack_at IS NULL OR discard_ack_at < discarded_at) "
            "RETURNING evid_id",
            (evid_id, item["discarded_at"]),
        ).fetchone()
        (done if row else skipped).append(evid_id)
    warnings = [f"{i} cambió desde que abriste esta pantalla: no se marcó. Actualiza la lista." for i in skipped]
    record(conn, "matrix_discards_acknowledged", actor.username, user_id=actor.user_id,
           detail={"evidencias": done, "sin_marcar": skipped})  # fmt: skip
    return AckResult(done, skipped, warnings)
