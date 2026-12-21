"""Validación de estructura del JSON del procesador antes de tocar la base de datos."""

import json

import pytest

from api.db.load_json import LoadError, read_document, validate_document


def test_synthetic_document_is_valid(make_document):
    assert validate_document(make_document()) == []


@pytest.mark.parametrize(
    ("mutate", "fragment"),
    [
        (lambda d: d.update(schema_version="2.0"), "schema_version"),
        (lambda d: d.pop("chunks"), "chunks"),
        (lambda d: d["document"].update(sha256="xyz"), "sha256"),
        (lambda d: d["document"].update(page_count=5), "page_count"),
        (lambda d: d["document"].update(source_file=""), "source_file"),
        (lambda d: d["pages"][1].update(pdf_page=7), "$.pages[1].pdf_page"),
        (lambda d: d["pages"][0]["clean"].pop("text"), "$.pages[0].clean"),
        (lambda d: d["pages"][0]["printed"].pop("confidence"), "$.pages[0].printed"),
        (lambda d: d["pages"][0].update(text_source=None), "$.pages[0].text_source"),
        (lambda d: d["chunks"][0].update(index=3), "$.chunks[0].index"),
        (lambda d: d["chunks"][0].update(pdf_page_end=99), "$.chunks[0]"),
        (lambda d: d["chunks"][1].update(pdf_page_start=3, pdf_page_end=2), "$.chunks[1]"),
        (lambda d: d["chunks"][0].update(text=""), "$.chunks[0].text"),
        (lambda d: d["chunks"][0].update(page_spans=[]), "$.chunks[0].page_spans"),
        (lambda d: d["manual_rules"].append("x") or d.update(manual_rules={}), "manual_rules"),
    ],
)
def test_structural_errors_are_reported_with_their_path(make_document, mutate, fragment):
    data = make_document()
    mutate(data)
    errors = validate_document(data)
    assert errors, "debería haber errores"
    assert any(fragment in error for error in errors), errors


def test_non_object_is_rejected():
    assert validate_document([]) != []


def test_read_document_reports_missing_and_broken_files(tmp_path):
    with pytest.raises(LoadError, match="No existe"):
        read_document(tmp_path / "no_existe.json")
    broken = tmp_path / "roto.json"
    broken.write_text("{ no es json", encoding="utf-8")
    with pytest.raises(LoadError, match="JSON"):
        read_document(broken)


def test_read_document_reads_utf8(tmp_path, make_document):
    path = tmp_path / "doc.json"
    path.write_text(json.dumps(make_document(), ensure_ascii=False), encoding="utf-8")
    assert read_document(path)["pages"][0]["clean"]["text"].startswith("Texto limpio de la página 1")
