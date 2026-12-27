"""Tarea 4c: página impresa contra las tablas de referencia (solo filas verificadas).

Regla "mejor nulo que equivocado":
- con valor esperado: el sistema da ese número o nulo, nunca otro;
- sin valor esperado: el sistema da nulo;
- nunca un número incorrecto con confianza alta.
"""

import csv
from pathlib import Path

import pytest

from processor.extract import extract_pages
from processor.printed_page import Confidence, detect_printed_pages

pytestmark = pytest.mark.fixtures_required

GROUND_TRUTH = Path(__file__).resolve().parents[1] / "ground_truth"
METHODS = {"imagen", "vecinas"}


def load_rows(name: str) -> list[dict]:
    with open(GROUND_TRUTH / f"{name}.csv", encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def verified(name: str) -> list[dict]:
    return [r for r in load_rows(name) if r["estado"] == "verificada"]


ALL_TABLES = ["respuestas", "oficio", "men", "restrepo", "revista"]


@pytest.mark.parametrize("name", ALL_TABLES)
def test_ground_truth_files_are_well_formed(name):
    rows = load_rows(name)
    assert rows
    for r in rows:
        assert r["estado"] in {"verificada", "no_verificada"}, r
        assert r["metodo_verificacion"] in METHODS | {""}, r
        if r["estado"] == "no_verificada":
            assert r["metodo_verificacion"] == "", r
        assert r["printed_page"] == "" or r["printed_page"].isdigit(), r


@pytest.mark.parametrize("name", ALL_TABLES)
def test_verified_rows_declare_their_method(name):
    assert all(r["metodo_verificacion"] in METHODS for r in verified(name))


def check_book(path, name):
    results = {r.pdf_page: r for r in detect_printed_pages(extract_pages(path))}
    rows = verified(name)
    assert rows, f"{name}: no hay filas verificadas"
    for row in rows:
        n = int(row["pdf_page"])
        expected = row["printed_page"] or None
        got = results[n]
        if expected is None:
            assert got.printed_page is None, (name, n, got)
        else:
            assert got.printed_page in (expected, None), (name, n, got)
        if got.confidence is Confidence.HIGH:
            assert got.printed_page == expected, (name, n, got)
            assert got.raw is not None and expected in got.raw, (name, n, got)  # lectura limpia
        # La secuencia pesa más que el número leído: un número de la capa de texto que
        # contradice la referencia nunca se devuelve.
        seen = row["numero_en_capa_texto"].replace(" ", "")
        if seen and expected and seen != expected:
            assert got.printed_page != seen, (name, n, got)
    return results


def test_respuestas_verified_pages(respuestas_pdf):
    results = check_book(respuestas_pdf, "respuestas")
    # Dato verificado de CLAUDE.md
    assert results[40].printed_page == "44" and results[40].confidence is Confidence.HIGH
    assert results[41].printed_page == "45" and results[41].confidence is Confidence.HIGH
    # Correcto, pero hubo que corregir caracteres: inferida, con el texto leído a la vista (R2).
    for n, value, raw in ((115, "130", "13 O"), (118, "133", "I 33")):
        assert results[n].printed_page == value
        assert results[n].confidence is Confidence.INFERRED
        assert results[n].raw == raw


def test_oficio_verified_pages(oficio_pdf):
    check_book(oficio_pdf, "oficio")


def test_men_report_has_no_page_numbers(men_pdf):
    """Prueba permanente (Paso 4, tarea 7): el informe del MEN no tiene números de página visibles.

    Antes, los puntos de una lista ("3.", "4.") y los números de fila de una tabla salían como páginas
    seguras. Todas sus páginas deben salir nulas.
    """
    rows = verified("men")
    assert len(rows) == 165 and all(r["printed_page"] == "" for r in rows)
    results = check_book(men_pdf, "men")
    assert all(r.printed_page is None and r.confidence is Confidence.NONE for r in results.values())


@pytest.mark.parametrize("name, fixture", [("restrepo", "restrepo_pdf"), ("revista", "revista_pdf")])
def test_education_documents_verified_pages(name, fixture, request):
    if not verified(name):
        pytest.skip(f"{name}: la tabla de referencia espera la verificación del desarrollador")
    check_book(request.getfixturevalue(fixture), name)
