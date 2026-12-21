"""Lectura de la matriz del investigador (Excel), **siempre en modo solo lectura**.

Reglas duras (CLAUDE.md §3): nunca se escribe en el archivo; openpyxl se abre con
``read_only=True`` y el libro se cierra al terminar. Los encabezados están en la fila 3 y
los datos empiezan en la fila 4.
"""

from __future__ import annotations

import re
import warnings
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from zipfile import BadZipFile

MATRIX_FILENAME = "Matriz Maestra Codificacion Bourdieu Integrada V7.xlsx"
DOCS_SHEET = "01 Matriz Maestra"
EVIDENCE_SHEET = "09 Registro Evidencias"
FIRST_DATA_ROW = 4

_DOC_ID = re.compile(r"^DOC-([0-9]{3,})$")
_EVID_ID = re.compile(r"^EVID-([0-9]{3,})$")


class MatrixError(Exception):
    """No se pudo leer la matriz. El mensaje está en español."""


@dataclass(frozen=True)
class MatrixIds:
    doc_max: int  # 0 si no hay ninguno
    doc_count: int
    evid_max: int
    evid_count: int
    ignored: list[str] = field(default_factory=list)  # celdas con algo que no es un ID válido


@contextmanager
def _quiet_openpyxl() -> Iterator[None]:
    """openpyxl avisa de que «eliminará» la validación de datos y el formato condicional que no
    entiende. Solo pasaría al guardar, y la matriz nunca se guarda: el aviso se silencia."""
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", category=UserWarning, module="openpyxl")
        yield


def open_matrix(path: Path):
    """Abre la matriz en modo solo lectura. Quien la abre debe cerrarla (``wb.close()``)."""
    from openpyxl import load_workbook

    path = Path(path)
    if not path.is_file():
        raise MatrixError(f"No existe la matriz: {path}")
    try:
        with _quiet_openpyxl():
            return load_workbook(path, read_only=True, data_only=True)
    except (BadZipFile, OSError, KeyError, ValueError) as exc:
        raise MatrixError(f"No se pudo abrir la matriz como Excel (.xlsx): {path} ({exc})") from exc


def _column_a_ids(workbook, sheet: str, pattern: re.Pattern[str]) -> tuple[int, int, list[str]]:
    if sheet not in workbook.sheetnames:
        raise MatrixError(f"La matriz no tiene la hoja «{sheet}».")
    highest, count, ignored = 0, 0, []
    rows = workbook[sheet].iter_rows(min_row=FIRST_DATA_ROW, max_col=1, values_only=True)
    for row_number, (value,) in enumerate(rows, start=FIRST_DATA_ROW):
        if value is None or (isinstance(value, str) and not value.strip()):
            continue
        match = pattern.match(value.strip()) if isinstance(value, str) else None
        if match is None:
            ignored.append(f"{sheet}!A{row_number}: {value!r}")
            continue
        count += 1
        highest = max(highest, int(match.group(1)))
    return highest, count, ignored


def read_matrix_ids(path: Path) -> MatrixIds:
    """DOC_ID más alto de la hoja 01 y EVID_ID más alto de la hoja 09 (columna A)."""
    workbook = open_matrix(path)
    try:
        with _quiet_openpyxl():
            doc_max, doc_count, doc_ignored = _column_a_ids(workbook, DOCS_SHEET, _DOC_ID)
            evid_max, evid_count, evid_ignored = _column_a_ids(workbook, EVIDENCE_SHEET, _EVID_ID)
    finally:
        workbook.close()
    return MatrixIds(doc_max, doc_count, evid_max, evid_count, doc_ignored + evid_ignored)
