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
