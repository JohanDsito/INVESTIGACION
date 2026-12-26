"""Lectura de los códigos teóricos (hoja 02) y de la lista de riesgos (hoja 12), solo lectura.

Las pruebas usan códigos inventados: los reales son material del cliente y no se versionan.
"""

import hashlib
from pathlib import Path

import pytest

from api.db.codes import read_codes
from api.db.matrix import MatrixError

REAL_MATRIX = (
    Path(__file__).resolve().parents[3] / "fixtures" / "Matriz Maestra Codificacion Bourdieu Integrada V7.xlsx"
)


def _matrix(make_matrix, tmp_path, codes, risks=("Ninguno", "Riesgo de prueba")):
    return make_matrix(tmp_path / "m.xlsx", codes=codes, risks=risks)


def _row(code):
    return (code, f"Categoría {code}", f"Definición de {code}", f"Evidencia mínima de {code}",
            f"Codificar {code} cuando…", f"No codificar {code} cuando…", "Ninguno",
            "ED, ES", "09", f"Fundamento de {code}")  # fmt: skip


def test_reads_codes_in_order_with_all_columns(tmp_path, make_matrix):
    path = _matrix(make_matrix, tmp_path, [_row("TST"), _row("TST-AB"), None, _row("PRB")])
    data = read_codes(path)

    assert [c.code for c in data.codes] == ["TST", "TST-AB", "PRB"]
    first = data.codes[0]
    assert first.category == "Categoría TST"
    assert first.minimum_evidence == "Evidencia mínima de TST"
    assert first.code_when == "Codificar TST cuando…"
    assert first.do_not_code_when == "No codificar TST cuando…"
    assert first.theoretical_basis == "Fundamento de TST"
    assert [c.position for c in data.codes] == [1, 2, 3]
    assert data.risks == ["Ninguno", "Riesgo de prueba"]


def test_risk_column_is_found_by_its_header(tmp_path, make_matrix):
    data = read_codes(_matrix(make_matrix, tmp_path, [_row("TST")], risks=("A", "B", "C")))
    assert data.risks == ["A", "B", "C"]


@pytest.mark.parametrize("bad", ["tst", "TST 1", "TST_A", "-TST", "TST-"])
def test_badly_formed_codes_are_an_error(tmp_path, make_matrix, bad):
    with pytest.raises(MatrixError, match="Código teórico mal formado"):
        read_codes(_matrix(make_matrix, tmp_path, [_row("TST"), _row(bad)]))


def test_duplicate_codes_are_an_error(tmp_path, make_matrix):
    with pytest.raises(MatrixError, match="repetido"):
        read_codes(_matrix(make_matrix, tmp_path, [_row("TST"), _row("TST")]))


def test_duplicate_risks_are_an_error(tmp_path, make_matrix):
    with pytest.raises(MatrixError, match="repetido"):
        read_codes(_matrix(make_matrix, tmp_path, [_row("TST")], risks=("A", "A")))


def test_unexpected_headers_are_an_error(tmp_path, make_matrix):
    from openpyxl import load_workbook

    path = _matrix(make_matrix, tmp_path, [_row("TST")])
    wb = load_workbook(path)  # matriz sintética de la prueba, no la del cliente
    wb["02 Libro Codigos"]["D3"] = "Otra cosa"
    wb.save(path)
    with pytest.raises(MatrixError, match="Evidencia mínima"):
        read_codes(path)


def test_missing_sheets_or_risk_column_are_an_error(tmp_path, make_matrix):
    with pytest.raises(MatrixError, match="02 Libro Codigos"):
        read_codes(make_matrix(tmp_path / "a.xlsx", risks=("A",)))
    with pytest.raises(MatrixError, match="12 Listas Validacion"):
        read_codes(make_matrix(tmp_path / "b.xlsx", codes=[_row("TST")]))


def test_empty_code_list_is_an_error(tmp_path, make_matrix):
    with pytest.raises(MatrixError, match="ningún código"):
        read_codes(_matrix(make_matrix, tmp_path, []))


@pytest.mark.fixtures_required
def test_real_matrix_has_31_codes_and_16_risks_and_is_not_modified():
    if not REAL_MATRIX.is_file():
        pytest.skip("Falta la matriz en fixtures/ (material del cliente).")
    before = hashlib.sha256(REAL_MATRIX.read_bytes()).hexdigest()
    data = read_codes(REAL_MATRIX)
    assert len(data.codes) == 31
    assert len(data.risks) == 16
    assert all(c.minimum_evidence and c.code_when and c.do_not_code_when for c in data.codes)
    assert hashlib.sha256(REAL_MATRIX.read_bytes()).hexdigest() == before


# --- Estatutos de evidencia (hoja «00 Manual Uso») ---------------------------------------------


def _statuses_matrix(make_matrix, tmp_path, statuses):
    return make_matrix(tmp_path / "s.xlsx", codes=[_row("TST")], risks=("Ninguno",), statuses=statuses)


def _status_rows(base, **changes):
    rows = [list(r) for r in base]
    for code, value in changes.items():
        for r in rows:
            if r[0] == code.replace("_", "-"):
                r[1] = value
    return [tuple(r) for r in rows]


def test_reads_the_evidence_statuses_table_by_its_title(tmp_path, make_matrix):
    data = read_codes(make_matrix(tmp_path / "m.xlsx", codes=[_row("TST")], risks=("Ninguno",)))
    assert [s.code for s in data.statuses] == ["ED", "ES", "EC", "IR", "HP", "EN", "NA", "EC-T"]
    ed = data.statuses[0]
    assert (ed.category, ed.operational_definition, ed.usage, ed.parent_code) == (
        "Estatuto de prueba ED", "Definición de ED", "Uso de ED", None,
    )
    sub = data.statuses[-1]
    assert (sub.parent_code, sub.category, sub.usage) == ("EC", "Subtipo de EC: prueba temporal", None)
    assert [s.position for s in data.statuses] == list(range(1, 9))


def test_statuses_must_be_exactly_the_matrix_list(tmp_path, make_matrix, status_rows):
    rows = [r for r in status_rows if r[0] != "NA"]
    with pytest.raises(MatrixError, match="faltan: NA"):
        read_codes(_statuses_matrix(make_matrix, tmp_path, rows))
    rows = status_rows + [("XX", "Otro", None, None)]
    with pytest.raises(MatrixError, match="XX"):
        read_codes(_statuses_matrix(make_matrix, tmp_path, rows))


@pytest.mark.parametrize("bad", ["EC-", "ZZ-T", "ec-t", "EC T"])
def test_badly_formed_subtypes_are_an_error(tmp_path, make_matrix, status_rows, bad):
    rows = status_rows + [(bad, "Subtipo", None, None)]
    with pytest.raises(MatrixError, match="mal formado"):
        read_codes(_statuses_matrix(make_matrix, tmp_path, rows))


def test_duplicate_or_unlabelled_statuses_are_an_error(tmp_path, make_matrix, status_rows):
    with pytest.raises(MatrixError, match="repetido"):
        read_codes(_statuses_matrix(make_matrix, tmp_path, status_rows + [("ED", "Otra vez", None, None)]))
    with pytest.raises(MatrixError, match="sin categoría"):
        read_codes(_statuses_matrix(make_matrix, tmp_path, _status_rows(status_rows, ES="")))


def test_missing_manual_sheet_or_table_is_an_error(tmp_path, make_matrix):
    from openpyxl import load_workbook

    with pytest.raises(MatrixError, match="00 Manual Uso"):
        read_codes(_statuses_matrix(make_matrix, tmp_path, None))
    path = make_matrix(tmp_path / "t.xlsx", codes=[_row("TST")], risks=("Ninguno",))
    wb = load_workbook(path)  # matriz sintética de la prueba, no la del cliente
    wb["00 Manual Uso"]["E4"] = "Otra tabla"
    wb.save(path)
    with pytest.raises(MatrixError, match="Estatuto epistemológico"):
        read_codes(path)
    wb["00 Manual Uso"]["E4"] = "4. Estatuto epistemológico de la evidencia y subtipos operativos"
    wb["00 Manual Uso"]["F5"] = "Nombre"
    wb.save(path)
    with pytest.raises(MatrixError, match="Categoría"):
        read_codes(path)


@pytest.mark.fixtures_required
def test_real_matrix_statuses_match_the_summary_cell_and_the_list():
    """La tabla del manual tiene los 7 estatutos de la hoja 12 (y subtipos), con los mismos
    nombres que la celda de resumen «Estatutos de evidencia» de la misma hoja."""
    if not REAL_MATRIX.is_file():
        pytest.skip("Falta la matriz en fixtures/ (material del cliente).")
    import re

    from openpyxl import load_workbook

    before = hashlib.sha256(REAL_MATRIX.read_bytes()).hexdigest()
    data = read_codes(REAL_MATRIX)
    main = [s for s in data.statuses if s.parent_code is None]
    assert [s.code for s in main] == ["ED", "ES", "EC", "IR", "HP", "EN", "NA"]
    assert all(s.parent_code == "EC" for s in data.statuses if s.parent_code)
    assert len(data.statuses) > len(main)  # subtipos de EC

    wb = load_workbook(REAL_MATRIX, read_only=True, data_only=True)
    try:
        summary = next(
            row[1] for row in wb["00 Manual Uso"].iter_rows(values_only=True)
            if row[0] == "Estatutos de evidencia"
        )
    finally:
        wb.close()
    pairs = dict(re.findall(r"([A-Z]{2}) = ([^;.]+)", summary))
    assert {s.code: s.category.lower() for s in main} == {k: v.strip().lower() for k, v in pairs.items()}
    assert hashlib.sha256(REAL_MATRIX.read_bytes()).hexdigest() == before
