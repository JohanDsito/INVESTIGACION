"""Códigos teóricos (hoja 02) y riesgos epistemológicos (hoja 12) desde la matriz.

Son material del cliente: no se escriben en el repositorio. Se leen de la matriz en modo
solo lectura y se cargan en la base con ``python -m api.db cargar-codigos``.

- Hoja «02 Libro Codigos»: encabezados en la fila 3 (se comprueban), un código por fila desde
  la 4. Los códigos tienen la forma ``ABC`` o ``ABC-DE`` (mayúsculas y guiones).
- Hoja «12 Listas Validacion»: identificadores de lista en la fila 1; la lista de riesgos es la
  columna cuyo encabezado es ``RiesgoEpistemologico`` (se busca por nombre, no por letra) y sus
  valores empiezan en la fila 2.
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
class CodesData:
    codes: list[TheoryCode]
    risks: list[str]


@dataclass
class CodesReport:
    codes_added: int = 0
    codes_updated: int = 0
    codes_unchanged: int = 0
    codes_not_in_matrix: list[str] = field(default_factory=list)
    risks_added: int = 0
    risks_unchanged: int = 0
    risks_not_in_matrix: list[str] = field(default_factory=list)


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
            risks = _read_lists(workbook, [RISK_HEADER])[RISK_HEADER]
    finally:
        workbook.close()
    return CodesData(codes, risks)


_CODE_FIELDS = [f.name for f in fields(TheoryCode)]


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
    return report
