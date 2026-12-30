"""Archivo para pegar en la matriz (Paso 5, CLAUDE.md §23): generador del .xlsx, sin base de datos.

Las pruebas con la matriz real leen sus encabezados y las listas de la **hoja 12** directamente, en
modo solo lectura, y comprueban que el archivo no cambia. Los valores reales de las listas (riesgos,
códigos) son material del cliente: se usan en memoria y no se escriben en el repositorio.
"""

from __future__ import annotations

import hashlib
import io
import re
import warnings
import zipfile
from datetime import date, datetime, timezone
from pathlib import Path

import pytest
from openpyxl import load_workbook

from api import evidences as ev
from api import export as ex

REAL_MATRIX = Path(__file__).resolve().parents[3] / "fixtures" / "Matriz Maestra Codificacion Bourdieu Integrada V7.xlsx"
NOW = datetime(2026, 12, 30, 15, 0, tzinfo=timezone.utc)


def evidence(evid_id="EVID-001", **fields) -> ev.Evidence:
    base = dict(
        evid_id=evid_id, doc_id="DOC-016", source_file="decreto.pdf", title="Decreto 2343 de 1980",
        registered_on=date(2026, 12, 30), evidence_status="ED", primary_source_consulted="Sí",
        quote="Los exámenes de Estado…", page_locator="p. 1 (sin página impresa)", claim=None,
        theory_code=None, hypothesis="HP-01", contrast_doc_id=None, verification_status="Pendiente",
        support_strength="E1 — Directa", epistemic_risk=None, locator="decreto.pdf, PDF p. 1", notes=None,
        chunk_id=1, pdf_page_start=1, pdf_page_end=1, printed_page_start=None, printed_page_end=None,
        printed_confidence_start="none", printed_confidence_end="none", printed_needs_review=True,
        exported_at=None, discarded_at=None, discard_reason=None, created_at=NOW, updated_at=NOW,
    )  # fmt: skip
    base.update(fields)
    return ev.Evidence(**base)


def form(doc_id="DOC-064", **fields) -> ex.DocumentForm:
    base = dict(doc_id=doc_id, corpus_category=None, title="El oficio de sociólogo", authors="Bourdieu, P.",
                year_period="1973", source_type=None, institution="Siglo XXI", source_file="oficio.pdf",
                updated_at=NOW)  # fmt: skip
    base.update(fields)
    return ex.DocumentForm(**base)


def build(documents=(), new=(), changed=(), discarded=(), warnings_=()) -> bytes:
    return ex.build_workbook(documents=list(documents), new=list(new), changed=list(changed),
                             discarded=list(discarded), generated_on=date(2026, 12, 30), warnings=list(warnings_))  # fmt: skip


def load(data: bytes):
    return load_workbook(io.BytesIO(data))


def sheet_xml(data: bytes, title: str) -> str:
    wb = load(data)
    index = wb.sheetnames.index(title) + 1
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return z.read(f"xl/worksheets/sheet{index}.xml").decode("utf-8")


# --- Forma del archivo ------------------------------------------------------------------------


def test_sheets_in_order_and_headers_like_the_matrix():
    wb = load(build([form()], [evidence()], [evidence("EVID-002")]))
    assert wb.sheetnames == [ex.SHEET_HOWTO, ex.SHEET_01, ex.SHEET_09_NEW, ex.SHEET_09_CHANGED, ex.SHEET_DISCARDED]
    for name in (ex.SHEET_09_NEW, ex.SHEET_09_CHANGED):
        assert [c.value for c in wb[name][1]] == list(ex.SHEET09_HEADERS)
    assert [c.value for c in wb[ex.SHEET_01][1]] == list(ex.SHEET01_HEADERS)
    assert len(ex.SHEET09_HEADERS) == 17 and len(ex.SHEET01_HEADERS) == 9


def test_evidence_row_in_the_columns_of_sheet_09():
    e = evidence(claim="Sostiene la hipótesis", theory_code="TST", contrast_doc_id="DOC-002",
                 epistemic_risk="Riesgo de prueba", notes="Nota de Luis")  # fmt: skip
    row = [c.value for c in load(build(new=[e]))[ex.SHEET_09_NEW][2]]
    assert row == [
        "EVID-001", "DOC-016", None, datetime(2026, 12, 30), "ED", "Sí", "Los exámenes de Estado…",
        "p. 1 (sin página impresa)", "Sostiene la hipótesis", "TST", "HP-01", "DOC-002", "Pendiente",
        "E1 — Directa", "Riesgo de prueba", "decreto.pdf, PDF p. 1", "Nota de Luis",
    ]  # fmt: skip


def test_document_row_in_the_columns_of_sheet_01():
    row = [c.value for c in load(build([form(corpus_category="Libros", source_type="Libro")]))[ex.SHEET_01][2]]
    assert row == ["DOC-064", "Libros", None, "El oficio de sociólogo", "Bourdieu, P.", None, "1973",
                   "Libro", "Siglo XXI"]  # fmt: skip


# --- Condición 2: sin dato = sin valor (None), nunca "" ------------------------------------------


def test_column_c_and_empty_fields_have_no_value_never_an_empty_string():
    e = evidence(claim="", notes="   ", locator=None, theory_code=None, primary_source_consulted=None)
    data = build([form(title="", authors=None)], [e], [evidence("EVID-002")])
    wb = load(data)
    for name in (ex.SHEET_01, ex.SHEET_09_NEW, ex.SHEET_09_CHANGED):
        for row in wb[name].iter_rows(min_row=2):
            for cell in row:
                assert cell.value != "", f"{name}!{cell.coordinate} es una cadena vacía"
        if name != ex.SHEET_01:
            assert all(row[2].value is None for row in wb[name].iter_rows(min_row=2))
    # En el XML las celdas sin dato ni siquiera existen: «Saltar blancos» no pisa nada.
    xml = sheet_xml(data, ex.SHEET_09_NEW)
    assert '<c r="C2"' not in xml and '<c r="I2"' not in xml and '<c r="Q2"' not in xml
    assert "<t></t>" not in xml and "<t/>" not in xml


# --- Condición 3: fechas reales y textos que parecen fórmulas ------------------------------------


def test_the_registration_date_is_a_real_date():
    cell = load(build(new=[evidence()]))[ex.SHEET_09_NEW]["D2"]
    assert cell.is_date and cell.value == datetime(2026, 12, 30)
    assert cell.number_format == "yyyy-mm-dd"


@pytest.mark.parametrize("text", ["=SUMA(A1:A3)", "-menos de lo esperado", "+más cobertura", "@mención",
                                  "=HYPERLINK(\"http://ejemplo\")"])  # fmt: skip
def test_text_that_looks_like_a_formula_is_saved_as_text(text):
    data = build([form(title=text)], [evidence(quote=text, claim=text, notes=text)])
    for name, coordinate in ((ex.SHEET_09_NEW, "G2"), (ex.SHEET_09_NEW, "I2"), (ex.SHEET_09_NEW, "Q2"),
                             (ex.SHEET_01, "D2")):  # fmt: skip
        cell = load(data)[name][coordinate]
        assert cell.value == text and cell.data_type == "s" and cell.quotePrefix
        assert "<f>" not in sheet_xml(data, name)


def test_control_characters_that_excel_rejects_are_removed():
    cell = load(build(new=[evidence(quote="uno\x00dos\x0btres\ncuatro")]))[ex.SHEET_09_NEW]["G2"]
    assert cell.value == "unodostres\ncuatro"


# --- Hojas de ayuda ---------------------------------------------------------------------------


def _text(ws) -> str:
    return "\n".join(str(c.value) for row in ws.iter_rows() for c in row if c.value is not None)


def test_how_to_paste_has_the_required_steps():
    text = _text(load(build([form()], [evidence()], [evidence("EVID-002")]))[ex.SHEET_HOWTO])
    for needle in ("Pegado especial", "Valores", "Saltar blancos", "primero la hoja 01", "columna AP",
                   "Ctrl+B", "Ya las pegué en mi matriz", "copia de seguridad"):  # fmt: skip
        assert needle in text, needle
    assert text.index("hoja 01") < text.index("hoja 09")


def test_limit_warnings_are_written_on_the_how_to_sheet():
    text = _text(load(build(new=[evidence()], warnings_=["Aviso de prueba sobre la fila 803"]))[ex.SHEET_HOWTO])
    assert "Aviso de prueba sobre la fila 803" in text


def test_discarded_sheet_is_only_informative():
    row = ex.DiscardedRow(evid_id="EVID-003", doc_id="DOC-016", discarded_at=NOW, discard_reason="Repetida",
                          exported_at=NOW)  # fmt: skip
    ws = load(build(discarded=[row]))[ex.SHEET_DISCARDED]
    values = [c.value for c in ws[2]]
    assert values[0] == "EVID-003" and "Repetida" in values
    assert ws[1][0].value == "EVID_ID"


# --- Avisos de los límites de la matriz (condición 5) ---------------------------------------------


def test_no_limit_warnings_far_from_the_limits():
    assert ex.limit_warnings(evid_last=10, doc_last=70) == []


def test_warns_when_approaching_row_803_of_sheet_09():
    (message,) = ex.limit_warnings(evid_last=800 - 50, doc_last=70)  # fila 753
    assert "803" in message and "753" in message


def test_warns_when_approaching_row_500_of_sheet_01():
    (message,) = ex.limit_warnings(evid_last=10, doc_last=500 - 50)  # fila 453
    assert "500" in message and "453" in message


def test_warns_harder_when_past_the_limits():
    messages = ex.limit_warnings(evid_last=801, doc_last=498)
    assert len(messages) == 2 and all("ya pasa" in m for m in messages)


# --- Condición 1: el sistema nunca guarda la matriz con openpyxl ------------------------------------


def test_the_export_never_opens_a_workbook_from_disk():
    source = Path(ex.__file__).read_text(encoding="utf-8")
    assert "load_workbook" not in source and "open_matrix" not in source


def test_the_matrix_reader_never_saves():
    from api.db import matrix

    assert not re.search(r"\.save\(", Path(matrix.__file__).read_text(encoding="utf-8"))


# --- Con la matriz real (solo lectura) ---------------------------------------------------------


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture(scope="module")
def real_matrix():
    if not REAL_MATRIX.is_file():
        pytest.skip("Falta fixtures/ con la matriz real (material del cliente, no versionado).")
    before = _sha(REAL_MATRIX)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        wb = load_workbook(REAL_MATRIX, read_only=True, data_only=True)
    try:
        lists_rows = list(wb["12 Listas Validacion"].iter_rows(min_row=1, values_only=True))
        lists = {}
        for i, header in enumerate(lists_rows[0]):
            if header:
                lists[header] = [r[i] for r in lists_rows[1:] if i < len(r) and r[i] is not None]
        h09 = next(wb["09 Registro Evidencias"].iter_rows(min_row=3, max_row=3, max_col=17, values_only=True))
        h01 = next(wb["01 Matriz Maestra"].iter_rows(min_row=3, max_row=3, max_col=9, values_only=True))
    finally:
        wb.close()
    yield {"lists": lists, "h09": list(h09), "h01": list(h01)}
    assert _sha(REAL_MATRIX) == before  # la matriz no cambió


def test_headers_match_the_real_matrix(real_matrix):
    assert list(ex.SHEET09_HEADERS) == real_matrix["h09"]
    assert list(ex.SHEET01_HEADERS) == real_matrix["h01"]


def test_the_system_lists_are_the_lists_of_sheet_12(real_matrix):
    lists = real_matrix["lists"]
    assert list(ev.EVIDENCE_STATUS) == lists["EstatutoEvidencia"]
    assert list(ev.PRIMARY_SOURCE) == lists["FuentePrimaria"]
    assert list(ev.VERIFICATION_STATUS) == lists["EstatusVerificacion"]
    assert list(ev.SUPPORT_STRENGTH) == lists["FuerzaSustentacion"]
    assert ["HP-G", "HP-01", "HP-02", "HP-03", "HP-04", "HP-05"] == lists["Hipotesis"]


def test_every_list_value_in_the_file_is_valid_for_sheet_12(real_matrix):
    lists = real_matrix["lists"]
    risks = lists["RiesgoEpistemologico"]
    rows = [
        evidence(f"EVID-{i:03d}", evidence_status=status, primary_source_consulted=source,
                 verification_status=verification, support_strength=strength, hypothesis=hypothesis,
                 epistemic_risk=risks[i % len(risks)])
        for i, (status, source, verification, strength, hypothesis) in enumerate(zip(
            ev.EVIDENCE_STATUS, ev.PRIMARY_SOURCE * 3, ev.VERIFICATION_STATUS * 2, ev.SUPPORT_STRENGTH * 2,
            lists["Hipotesis"] * 2), start=1)
    ]  # fmt: skip
    ws = load(build(new=rows))[ex.SHEET_09_NEW]
    columns = {"E": "EstatutoEvidencia", "F": "FuentePrimaria", "K": "Hipotesis", "M": "EstatusVerificacion",
               "N": "FuerzaSustentacion", "O": "RiesgoEpistemologico"}  # fmt: skip
    for letter, list_name in columns.items():
        for cell in ws[letter][1:]:
            assert cell.value in lists[list_name], f"{cell.coordinate}: {cell.value!r}"
