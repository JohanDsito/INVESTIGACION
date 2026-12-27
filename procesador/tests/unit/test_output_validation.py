"""Tarea 7 (unitarias): validación a mano del JSON de salida (sin jsonschema)."""

import copy

import pytest

from processor.output import SCHEMA_VERSION, validate_document


def valid_doc() -> dict:
    page = {
        "pdf_page": 1,
        "width": 400.0,
        "height": 600.0,
        "text_layer": {"status": "text", "visible_chars": 20, "word_ratio": 1.0},
        "text_source": "pdf_text_layer",
        "extraction_error": None,
        "lines": [
            {"text": "44 RESPUESTAS", "top": 0.05, "bottom": 0.07, "left": 0.1, "right": 0.9},
            {"text": "Hola mundo.", "top": 0.1, "bottom": 0.12, "left": 0.1, "right": 0.9},
        ],
        "ocr": None,
        "printed": {
            "page": "44", "value": 44, "style": "arabic", "confidence": "high",
            "needs_review": False, "raw": "44", "source_line": 0,
        },
        "clean": {"text": "Hola mundo.", "removed": [{"line": 0, "reason": "page_number_line"}], "ends_with_hyphen": False},
    }  # fmt: skip
    chunk = {
        "chunk_id": "DOC-001-00001", "index": 1, "text": "Hola mundo.", "overlap_prev": 0,
        "pdf_page_start": 1, "pdf_page_end": 1, "printed_page_start": "44", "printed_page_end": "44",
        "printed_confidence_start": "high", "printed_confidence_end": "high",
        "page_spans": [{"pdf_page": 1, "char_start": 0, "char_end": 11, "line_start": 1, "line_end": 1}],
    }  # fmt: skip
    return {
        "schema_version": SCHEMA_VERSION,
        "processor_version": "0.2.0",
        "document": {
            "doc_id": "DOC-001",
            "source_file": "libro.pdf",
            "sha256": "a" * 64,
            "page_count": 1,
            "printed_page_summary": {"high": 1, "inferred": 0, "manual": 0, "none": 0, "needs_review": 0},
        },
        "config": {
            "ocr_lang": "spa+eng+fra", "ocr_dpi": 300, "min_chars": 10, "min_word_ratio": 0.6,
            "chunk_target_chars": 1000, "chunk_overlap_chars": 200,
        },  # fmt: skip
        "manual_rules": [],
        "pages": [page],
        "chunks": [chunk],
    }


def test_valid_document_has_no_errors():
    assert validate_document(valid_doc()) == []


def test_ocr_block_is_validated():
    doc = valid_doc()
    doc["pages"][0]["text_source"] = "ocr"
    doc["pages"][0]["ocr"] = {
        "lang": "spa", "dpi": 300, "image_width": 1000, "image_height": 2000,
        "words": [{"text": "Hola", "conf": 95.0, "left": 1, "top": 2, "width": 3, "height": 4,
                   "block": 1, "paragraph": 1, "line": 1}],
    }  # fmt: skip
    assert validate_document(doc) == []
    doc["pages"][0]["ocr"]["words"][0].pop("conf")
    assert any("conf" in e for e in validate_document(doc))


@pytest.mark.parametrize(
    "mutate, fragment",
    [
        (lambda d: d.pop("chunks"), "chunks"),
        (lambda d: d.update(schema_version="9.9"), "schema_version"),
        (lambda d: d["document"].update(sha256="xyz"), "sha256"),
        (lambda d: d["document"].update(page_count=2), "page_count"),
        (lambda d: d["pages"][0].update(pdf_page=2), "pdf_page"),
        (lambda d: d["pages"][0]["printed"].update(confidence="segura"), "confidence"),
        (lambda d: d["pages"][0]["printed"].update(value="44"), "value"),
        (lambda d: d["pages"][0].update(text_source="magia"), "text_source"),
        (lambda d: d["pages"][0].update(text_source="ocr"), "ocr"),  # ocr dice que hubo OCR pero no hay bloque
        (lambda d: d["pages"][0]["lines"][0].update(top=1.5), "top"),
        (lambda d: d["chunks"][0].update(pdf_page_end=5), "pdf_page_end"),
        (lambda d: d["chunks"][0].update(pdf_page_start=1, pdf_page_end=0), "pdf_page_end"),
        (lambda d: d["chunks"][0]["page_spans"][0].update(char_end=999), "char_end"),
        (lambda d: d["chunks"].append(copy.deepcopy(d["chunks"][0])), "chunk_id"),
        (lambda d: d["document"]["printed_page_summary"].update(high=7), "printed_page_summary"),
        (lambda d: d["pages"][0].pop("extraction_error"), "extraction_error"),
        (lambda d: d["pages"][0].update(extraction_error="Página 1: no coincide"), "extraction_error"),
        (lambda d: d["pages"][0]["text_layer"].update(status="unreadable"), "extraction_error"),
        (lambda d: d["pages"][0].update(text_source="none"), "text_source"),
    ],
)
def test_invalid_documents_are_reported(mutate, fragment):
    doc = valid_doc()
    mutate(doc)
    errors = validate_document(doc)
    assert errors, fragment
    assert any(fragment in e for e in errors), errors


def failed_page(doc: dict) -> dict:
    """La página de valid_doc() convertida en fallida: capa ilegible, sin OCR y sin texto."""
    page = doc["pages"][0]
    page.update(text_source="none", extraction_error="Página 1: el texto de PDFium no coincide", lines=[])
    page["text_layer"] = {"status": "unreadable", "visible_chars": 0, "word_ratio": None}
    page["printed"] = {"page": None, "value": None, "style": None, "confidence": "none", "needs_review": True,
                       "raw": None, "source_line": None}  # fmt: skip
    page["clean"] = {"text": "", "removed": [], "ends_with_hyphen": False}
    doc["chunks"] = []
    doc["document"]["printed_page_summary"] = {"high": 0, "inferred": 0, "manual": 0, "none": 1, "needs_review": 1}
    return doc


def test_failed_page_is_valid():
    assert validate_document(failed_page(valid_doc())) == []


def test_failed_page_cannot_have_lines():
    doc = failed_page(valid_doc())
    doc["pages"][0]["lines"] = [{"text": "x", "top": 0.1, "bottom": 0.2, "left": 0.1, "right": 0.2}]
    assert any("lines" in e for e in validate_document(doc))


def test_page_redone_with_ocr_keeps_the_reason():
    doc = valid_doc()
    page = doc["pages"][0]
    page.update(text_source="ocr", extraction_error="Página 1: el texto de PDFium no coincide")
    page["text_layer"] = {"status": "unreadable", "visible_chars": 0, "word_ratio": None}
    page["ocr"] = {"lang": "spa", "dpi": 300, "image_width": 10, "image_height": 20, "words": []}
    assert validate_document(doc) == []
