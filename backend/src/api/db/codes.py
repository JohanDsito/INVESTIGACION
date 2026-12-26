"""Códigos teóricos (hoja 02), estatutos de evidencia (hoja 00) y riesgos (hoja 12) desde la matriz.

Son material del cliente: no se escriben en el repositorio. Se leen de la matriz en modo
solo lectura y se cargan en la base con ``python -m api.db cargar-codigos``.

- Hoja «02 Libro Codigos»: encabezados en la fila 3 (se comprueban), un código por fila desde
  la 4. Los códigos tienen la forma ``ABC`` o ``ABC-DE`` (mayúsculas y guiones).
- Hoja «12 Listas Validacion»: identificadores de lista en la fila 1; la lista de riesgos es la
  columna cuyo encabezado es ``RiesgoEpistemologico`` (se busca por nombre, no por letra) y sus
  valores empiezan en la fila 2.
- Hoja «00 Manual Uso»: la tabla cuyo título es «… Estatuto epistemológico de la evidencia …»
  (se busca por el título, no por la letra), con los encabezados Código, Categoría, Definición
  operacional y Uso en la fila siguiente y una fila por estatuto o subtipo hasta la primera
  vacía. Deben estar los 7 estatutos de la hoja 12; un subtipo tiene la forma ``EC-T``.
- Cargar de nuevo actualiza los textos. Un código o riesgo que ya no está en la matriz no se
  borra (puede tenerlo una evidencia): se informa.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, fields
from pathlib import Path

import psycopg

from .matrix import MatrixError, _quiet_openpyxl, open_matrix

CODES_SHEET = "02 Libro Codigos"
MANUAL_SHEET = "00 Manual Uso"
STATUS_TITLE = "estatuto epistemológico de la evidencia"
STATUS_HEADERS = ("Código", "Categoría", "Definición operacional", "Uso")
# Los mismos de la hoja 12 y de la regla de evidences.evidence_status (migración 0004).
MAIN_STATUSES = ("ED", "ES", "EC", "IR", "HP", "EN", "NA")
_SUBTYPE = re.compile(r"^(ED|ES|EC|IR|HP|EN|NA)-[A-Z]+$")
LISTS_SHEET = "12 Listas Validacion"
RISK_HEADER = "RiesgoEpistemologico"

# Encabezados de la hoja 02 (fila 3) → columna de theory_codes, en orden A..J.
CODE_COLUMNS = (
    ("Código", "code"),
    ("Categoría", "category"),
    ("Definición operacional", "operational_definition"),
    ("Evidencia mínima", "minimum_evidence"),
    ("Codificar cuando...", "code_when"),
    ("No codificar cuando...", "do_not_code_when"),
    ("Error/prohibición", "error_prohibition"),
    ("Estatus permitidos", "allowed_statuses"),
    ("Hoja principal", "main_sheet"),
    ("Fundamento teórico", "theoretical_basis"),
)
_CODE = re.compile(r"^[A-Z]+(-[A-Z]+)*$")


@dataclass(frozen=True)
class TheoryCode:
    code: str
    position: int
    category: str | None
    operational_definition: str | None
    minimum_evidence: str | None
    code_when: str | None
    do_not_code_when: str | None
    error_prohibition: str | None
    allowed_statuses: str | None
    main_sheet: str | None
    theoretical_basis: str | None


@dataclass(frozen=True)
class EvidenceStatus:
    code: str
    position: int
    category: str
    operational_definition: str | None
    usage: str | None
    parent_code: str | None


@dataclass(frozen=True)
class CodesData:
    codes: list[TheoryCode]
    risks: list[str]
    statuses: list[EvidenceStatus] = field(default_factory=list)


@dataclass
class CodesReport:
    codes_added: int = 0
    codes_updated: int = 0
    codes_unchanged: int = 0
    codes_not_in_matrix: list[str] = field(default_factory=list)
    risks_added: int = 0
    risks_unchanged: int = 0
    risks_not_in_matrix: list[str] = field(default_factory=list)
    statuses_added: int = 0
    statuses_updated: int = 0
    statuses_unchanged: int = 0
    statuses_not_in_matrix: list[str] = field(default_factory=list)


def _text(value) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _header(value) -> str:
    return " ".join(str(value or "").split())


def _read_codes_sheet(workbook) -> list[TheoryCode]:
    if CODES_SHEET not in workbook.sheetnames:
        raise MatrixError(f"La matriz no tiene la hoja «{CODES_SHEET}».")
    sheet = workbook[CODES_SHEET]
    width = len(CODE_COLUMNS)
    headers = next(sheet.iter_rows(min_row=3, max_row=3, max_col=width, values_only=True), ())
    headers = [_header(h) for h in headers] + [""] * (width - len(headers))
    for column, ((expected, _), found) in enumerate(zip(CODE_COLUMNS, headers), start=1):
        if found != expected:
            raise MatrixError(
                f"La hoja «{CODES_SHEET}» no tiene el encabezado esperado en la columna {column} "
                f"(fila 3): se esperaba «{expected}» y hay «{found}»."
            )
    codes: list[TheoryCode] = []
    seen: dict[str, int] = {}
    for row_number, row in enumerate(
        sheet.iter_rows(min_row=4, max_col=width, values_only=True), start=4
    ):
        values = [_text(v) for v in row] + [None] * (width - len(row))
        code = values[0]
        if code is None:
            continue
        if not _CODE.match(code):
            raise MatrixError(
                f"Código teórico mal formado en «{CODES_SHEET}»!A{row_number}: {code!r} "
                "(se esperan mayúsculas, con guiones opcionales: ABC o ABC-DE)."
            )
        if code in seen:
            raise MatrixError(
                f"Código teórico repetido en «{CODES_SHEET}»: {code} (filas {seen[code]} y {row_number})."
            )
        seen[code] = row_number
        codes.append(TheoryCode(code, len(codes) + 1, *values[1:]))
    if not codes:
        raise MatrixError(f"La hoja «{CODES_SHEET}» no tiene ningún código desde la fila 4.")
    return codes


def _read_statuses(workbook) -> list[EvidenceStatus]:
    if MANUAL_SHEET not in workbook.sheetnames:
        raise MatrixError(f"La matriz no tiene la hoja «{MANUAL_SHEET}».")
    rows = [list(r) for r in workbook[MANUAL_SHEET].iter_rows(values_only=True)]
    where = None
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            if STATUS_TITLE in _header(value).lower():
                where = (r, c)
                break
        if where:
            break
    if where is None:
        raise MatrixError(
            f"La hoja «{MANUAL_SHEET}» no tiene la tabla «Estatuto epistemológico de la evidencia»."
        )
    r, c = where
    width = len(STATUS_HEADERS)

    def cells(row_index: int) -> list:
        row = rows[row_index] if row_index < len(rows) else []
        return (list(row[c : c + width]) + [None] * width)[:width]

    headers = [_header(h) for h in cells(r + 1)]
    for offset, (expected, found) in enumerate(zip(STATUS_HEADERS, headers)):
        if found != expected:
            raise MatrixError(
                f"La tabla de estatutos de «{MANUAL_SHEET}» no tiene el encabezado esperado "
                f"(fila {r + 2}, columna {c + offset + 1}): se esperaba «{expected}» y hay «{found}»."
            )
    statuses: list[EvidenceStatus] = []
    seen: dict[str, int] = {}
    row_index = r + 2
    while row_index < len(rows):
        code, category, definition, usage = (_text(v) for v in cells(row_index))
        if code is None:
            break  # la tabla termina en la primera fila sin código
        line = row_index + 1
        if code in MAIN_STATUSES:
            parent = None
        elif _SUBTYPE.match(code):
            parent = code.split("-", 1)[0]
        elif re.match(r"^[A-Z]{2}$", code):
            raise MatrixError(
                f"Estatuto «{code}» en «{MANUAL_SHEET}» (fila {line}) no está en la lista de la hoja 12."
            )
        else:
            raise MatrixError(
                f"Estatuto mal formado en «{MANUAL_SHEET}» (fila {line}): {code!r} "
                "(se espera uno de la hoja 12, como ED, o un subtipo, como EC-T)."
            )
        if code in seen:
            raise MatrixError(f"Estatuto repetido en «{MANUAL_SHEET}»: {code} (filas {seen[code]} y {line}).")
        if category is None:
            raise MatrixError(f"Estatuto {code} sin categoría en «{MANUAL_SHEET}» (fila {line}).")
        seen[code] = line
        statuses.append(EvidenceStatus(code, len(statuses) + 1, category, definition, usage, parent))
        row_index += 1
    missing = [s for s in MAIN_STATUSES if s not in seen]
    if missing:
        raise MatrixError(
            f"A la tabla de estatutos de «{MANUAL_SHEET}» le faltan: {', '.join(missing)}."
        )
    return statuses


def _read_lists(workbook, headers: list[str]) -> dict[str, list[str]]:
    if LISTS_SHEET not in workbook.sheetnames:
        raise MatrixError(f"La matriz no tiene la hoja «{LISTS_SHEET}».")
    sheet = workbook[LISTS_SHEET]
    first_row = [_header(h) for h in next(sheet.iter_rows(min_row=1, max_row=1, values_only=True), ())]
    result: dict[str, list[str]] = {}
    for header in headers:
        if header not in first_row:
            raise MatrixError(f"La hoja «{LISTS_SHEET}» no tiene la lista «{header}» en la fila 1.")
        column = first_row.index(header) + 1
        values: list[str] = []
        for (value,) in sheet.iter_rows(min_row=2, min_col=column, max_col=column, values_only=True):
            text = _text(value)
            if text is None:
                break  # la lista termina en la primera celda vacía
            if text in values:
                raise MatrixError(f"Valor repetido en la lista «{header}» de «{LISTS_SHEET}»: {text!r}.")
            values.append(text)
        result[header] = values
    return result


def read_validation_lists(path: Path, headers: list[str]) -> dict[str, list[str]]:
    """Listas de la hoja 12, buscadas por su identificador en la fila 1."""
    workbook = open_matrix(path)
    try:
        with _quiet_openpyxl():
            return _read_lists(workbook, headers)
    finally:
        workbook.close()


def read_codes(path: Path) -> CodesData:
    workbook = open_matrix(path)
    try:
        with _quiet_openpyxl():
            codes = _read_codes_sheet(workbook)
            statuses = _read_statuses(workbook)
            risks = _read_lists(workbook, [RISK_HEADER])[RISK_HEADER]
    finally:
        workbook.close()
    return CodesData(codes, risks, statuses)


_CODE_FIELDS = [f.name for f in fields(TheoryCode)]
_STATUS_FIELDS = [f.name for f in fields(EvidenceStatus)]


def load_codes(conn: psycopg.Connection, data: CodesData) -> CodesReport:
    """Inserta o actualiza códigos y riesgos en una transacción. No borra nada."""
    report = CodesReport()
    with conn.transaction():
        existing = {
            row[0]: row[1:]
            for row in conn.execute(f"SELECT {', '.join(_CODE_FIELDS)} FROM public.theory_codes")
        }
        for code in data.codes:
            values = tuple(getattr(code, name) for name in _CODE_FIELDS)
            if code.code not in existing:
                marks = ", ".join(["%s"] * len(values))
                conn.execute(
                    f"INSERT INTO public.theory_codes ({', '.join(_CODE_FIELDS)}) VALUES ({marks})",
                    values,
                )
                report.codes_added += 1
            elif tuple(existing[code.code]) != values[1:]:
                assignments = ", ".join(f"{name} = %s" for name in _CODE_FIELDS[1:])
                conn.execute(
                    f"UPDATE public.theory_codes SET {assignments} WHERE code = %s",
                    (*values[1:], code.code),
                )
                report.codes_updated += 1
            else:
                report.codes_unchanged += 1
        in_matrix = {c.code for c in data.codes}
        report.codes_not_in_matrix = sorted(set(existing) - in_matrix)

        risks = dict(conn.execute("SELECT value, position FROM public.epistemic_risks").fetchall())
        for position, value in enumerate(data.risks, start=1):
            if value not in risks:
                conn.execute(
                    "INSERT INTO public.epistemic_risks (value, position) VALUES (%s, %s)",
                    (value, position),
                )
                report.risks_added += 1
            else:
                if risks[value] != position:
                    conn.execute(
                        "UPDATE public.epistemic_risks SET position = %s WHERE value = %s",
                        (position, value),
                    )
                report.risks_unchanged += 1
        report.risks_not_in_matrix = sorted(set(risks) - set(data.risks))

        existing = {
            row[0]: row[1:]
            for row in conn.execute(f"SELECT {', '.join(_STATUS_FIELDS)} FROM public.evidence_statuses")
        }
        # Primero los estatutos y después los subtipos, que apuntan a ellos.
        for status in sorted(data.statuses, key=lambda s: s.parent_code is not None):
            values = tuple(getattr(status, name) for name in _STATUS_FIELDS)
            if status.code not in existing:
                marks = ", ".join(["%s"] * len(values))
                conn.execute(
                    f"INSERT INTO public.evidence_statuses ({', '.join(_STATUS_FIELDS)}) VALUES ({marks})",
                    values,
                )
                report.statuses_added += 1
            elif tuple(existing[status.code]) != values[1:]:
                assignments = ", ".join(f"{name} = %s" for name in _STATUS_FIELDS[1:])
                conn.execute(
                    f"UPDATE public.evidence_statuses SET {assignments} WHERE code = %s",
                    (*values[1:], status.code),
                )
                report.statuses_updated += 1
            else:
                report.statuses_unchanged += 1
        report.statuses_not_in_matrix = sorted(set(existing) - {s.code for s in data.statuses})
    return report
