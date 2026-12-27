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
            "chunk_target_chars": 1000, "chunk_overlap_chars": 200, "force_ocr": [],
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
        "mean_conf": 95.0, "unread_lines": [], "needs_review": False,
        "forced": False, "layer_similarity": None, "layer_chars": None,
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
    page["ocr"] = {"lang": "spa", "dpi": 300, "image_width": 10, "image_height": 20, "words": [],
                   "mean_conf": None, "unread_lines": [], "needs_review": False,
                   "forced": False, "layer_similarity": None, "layer_chars": None}  # fmt: skip
    assert validate_document(doc) == []


def ocr_doc(unread_lines, needs_review):
    doc = valid_doc()
    doc["pages"][0]["text_source"] = "ocr"
    doc["pages"][0]["ocr"] = {"lang": "spa", "dpi": 200, "image_width": 10, "image_height": 20, "words": [],
                              "mean_conf": None, "unread_lines": unread_lines, "needs_review": needs_review,
                              "forced": False, "layer_similarity": None, "layer_chars": None}  # fmt: skip
    return doc


def test_ocr_with_unread_lines_is_to_review():
    """Schema 1.2: líneas con tinta que el OCR no leyó; la página queda «OCR por verificar»."""
    assert validate_document(ocr_doc([[0.227, 0.236]], True)) == []


@pytest.mark.parametrize(
    "unread_lines, needs_review, fragment",
    [
        ([[0.2, 0.3]], False, "needs_review"),  # hay líneas sin leer pero no queda por verificar
        ([], True, "needs_review"),
        ([[0.3, 0.2]], True, "unread_lines"),  # arriba > abajo
        ([[0.2, 1.3]], True, "unread_lines"),  # fuera de 0–1
        ([[0.2]], True, "unread_lines"),
    ],
)
def test_unread_lines_are_validated(unread_lines, needs_review, fragment):
    errors = validate_document(ocr_doc(unread_lines, needs_review))
    assert any(fragment in e for e in errors), errors


def test_ocr_block_requires_the_new_fields():
    doc = ocr_doc([], False)
    doc["pages"][0]["ocr"].pop("unread_lines")
    assert any("unread_lines" in e for e in validate_document(doc))


# --- OCR forzado (esquema 1.3) ------------------------------------------------------------------


def forced_doc(similarity=97.3, chars=1200, ranges=([1, 1],)):
    doc = ocr_doc([], False)
    doc["config"]["force_ocr"] = [list(r) for r in ranges]
    doc["pages"][0]["ocr"].update(forced=True, layer_similarity=similarity, layer_chars=chars)
    return doc


def test_forced_page_is_valid():
    """Esquema 1.3: la página se rehízo con OCR a pedido; guarda el parecido y el largo de la capa, sin su texto."""
    assert validate_document(forced_doc()) == []


def test_forced_page_whose_layer_was_unreadable_has_no_similarity():
    doc = forced_doc(similarity=None, chars=None)
    page = doc["pages"][0]
    page["extraction_error"] = "Página 1: el texto de PDFium no coincide"
    page["text_layer"] = {"status": "unreadable", "visible_chars": 0, "word_ratio": None}
    assert validate_document(doc) == []


@pytest.mark.parametrize(
    ("mutate", "fragment"),
    [
        (lambda d: d["config"].pop("force_ocr"), "force_ocr"),
        (lambda d: d["config"].update(force_ocr=[[2, 2]]), "force_ocr"),  # el PDF tiene 1 página
        (lambda d: d["config"].update(force_ocr=[[1]]), "force_ocr"),
        (lambda d: d["config"].update(force_ocr=[]), "forced"),  # forzada sin estar en los rangos
        (lambda d: d["pages"][0]["ocr"].update(layer_similarity=120.0), "layer_similarity"),
        (lambda d: d["pages"][0]["ocr"].update(layer_chars=-1), "layer_chars"),
        (lambda d: d["pages"][0]["ocr"].pop("forced"), "forced"),
        (lambda d: d["pages"][0]["ocr"].update(forced=False), "layer_similarity"),  # sin forzar, sin parecido
    ],
)
def test_forced_ocr_is_validated(mutate, fragment):
    doc = forced_doc()
    mutate(doc)
    errors = validate_document(doc)
    assert any(fragment in e for e in errors), errors


def test_a_page_in_the_ranges_must_be_forced():
    doc = valid_doc()
    doc["config"]["force_ocr"] = [[1, 1]]
    errors = validate_document(doc)
    assert any("force_ocr" in e for e in errors), errors
