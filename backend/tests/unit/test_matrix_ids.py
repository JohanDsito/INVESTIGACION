"""Lectura en modo solo lectura de los DOC_ID (hoja 01) y EVID_ID (hoja 09) de la matriz."""

import hashlib

import pytest
from api.db.matrix import MatrixError, read_matrix_ids


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_reads_the_highest_ids(tmp_path, make_matrix):
    path = make_matrix(
        tmp_path / "m.xlsx",
        docs=["DOC-001", "DOC-063", None, "DOC-010"],
        evids=["EVID-002", "EVID-017"],
    )
    ids = read_matrix_ids(path)
    assert (ids.doc_max, ids.doc_count, ids.evid_max, ids.evid_count) == (63, 3, 17, 2)
    assert ids.ignored == []


def test_empty_evidence_sheet_gives_zero(tmp_path, make_matrix):
    ids = read_matrix_ids(make_matrix(tmp_path / "m.xlsx", docs=["DOC-005"]))
    assert (ids.evid_max, ids.evid_count) == (0, 0)


def test_ids_from_1000_on_and_surrounding_spaces(tmp_path, make_matrix):
    ids = read_matrix_ids(make_matrix(tmp_path / "m.xlsx", docs=[" DOC-1000 ", "DOC-999"]))
    assert ids.doc_max == 1000


def test_values_that_are_not_ids_are_reported_not_used(tmp_path, make_matrix):
    path = make_matrix(tmp_path / "m.xlsx", docs=["DOC-002", "DOC-7", "pendiente", 42, "doc-900"])
    ids = read_matrix_ids(path)
    assert ids.doc_max == 2
    assert len(ids.ignored) == 4
    assert any("01 Matriz Maestra!A5" in item and "DOC-7" in item for item in ids.ignored)


def test_missing_sheet_is_an_error(tmp_path, make_matrix):
    path = make_matrix(tmp_path / "m.xlsx", sheets=("01 Matriz Maestra",))
    with pytest.raises(MatrixError, match="09 Registro Evidencias"):
        read_matrix_ids(path)


def test_missing_or_broken_file_is_an_error(tmp_path, make_matrix):
    with pytest.raises(MatrixError, match="No existe"):
        read_matrix_ids(tmp_path / "no_existe.xlsx")
    broken = tmp_path / "roto.xlsx"
    broken.write_bytes(b"no es un excel")
    with pytest.raises(MatrixError):
        read_matrix_ids(broken)


def test_the_file_is_not_modified(tmp_path, make_matrix):
    path = make_matrix(tmp_path / "m.xlsx", docs=["DOC-001"], evids=["EVID-001"])
    before, mtime = _sha(path), path.stat().st_mtime_ns
    read_matrix_ids(path)
    assert _sha(path) == before
    assert path.stat().st_mtime_ns == mtime


@pytest.mark.fixtures_required
def test_real_matrix_has_doc_063_and_no_evidences():
    from pathlib import Path

    path = (
        Path(__file__).resolve().parents[3]
        / "fixtures"
        / "Matriz Maestra Codificacion Bourdieu Integrada V7.xlsx"
    )
    if not path.is_file():
        pytest.skip("Falta la matriz en fixtures/ (material del cliente).")
    before = _sha(path)
    ids = read_matrix_ids(path)
    assert (ids.doc_max, ids.doc_count) == (63, 63)
    assert (ids.evid_max, ids.evid_count) == (0, 0)
    assert ids.ignored == []
    assert _sha(path) == before
