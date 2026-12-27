"""Migración 0017: OCR por verificar (esquema 1.2 del JSON del procesador; Paso 4, tarea 7).

Tesseract puede saltarse líneas de un escaneo con ruido sin avisar. El procesador busca tinta que no
quedó bajo ninguna palabra leída y marca la página; la base guarda esa marca para mostrarla en la
búsqueda, el verificador y la interfaz.
"""

import psycopg
import pytest

from api.db.load_json import LoadError, load_document

pytestmark = pytest.mark.postgres


def review_flags(url):
    with psycopg.connect(url) as conn:
        return conn.execute("SELECT pdf_page, ocr_needs_review FROM pages ORDER BY pdf_page").fetchall()


def test_a_page_with_unread_lines_loads_as_ocr_to_review(migrated_db, make_document, ocr_document):
    with psycopg.connect(migrated_db) as conn:
        load_document(conn, ocr_document(make_document))
    assert review_flags(migrated_db) == [(1, False), (2, True), (3, False)]


def test_the_trimmed_json_sent_by_the_upload_also_carries_the_mark(migrated_db, make_document, ocr_document):
    """«processor subir» quita las cajas de palabras pero deja el resto del bloque ocr."""
    with psycopg.connect(migrated_db) as conn:
        load_document(conn, ocr_document(make_document, trimmed=True))
    assert review_flags(migrated_db)[1] == (2, True)


@pytest.mark.parametrize("schema", ["1.0", "1.1"])
def test_older_schemas_load_without_the_mark(migrated_db, make_document, schema):
    data = make_document()
    data["schema_version"] = schema
    if schema == "1.1":
        for page in data["pages"]:
            page["extraction_error"] = None
    with psycopg.connect(migrated_db) as conn:
        load_document(conn, data)
    assert all(flag is False for _, flag in review_flags(migrated_db))


def test_schema_1_2_requires_the_mark_on_ocr_pages(migrated_db, make_document, ocr_document):
    data = ocr_document(make_document)
    del data["pages"][1]["ocr"]["needs_review"]
    with psycopg.connect(migrated_db) as conn, pytest.raises(LoadError, match=r"pages\[1\]\.ocr\.needs_review"):
        load_document(conn, data)


def test_only_ocr_pages_can_be_marked(migrated_db, make_document):
    with psycopg.connect(migrated_db) as conn:
        load_document(conn, make_document())
        with pytest.raises(psycopg.errors.CheckViolation):
            conn.execute("UPDATE pages SET ocr_needs_review = true WHERE pdf_page = 1")


def test_schema_1_3_with_a_forced_page_loads_and_keeps_the_ranges(migrated_db, make_document, ocr_document):
    """Esquema 1.3 (OCR forzado): sin migración; los rangos quedan en processing_config."""
    data = ocr_document(make_document, review_page=None, schema="1.3")
    data["config"]["force_ocr"] = [[2, 2]]
    for page in data["pages"]:
        forced = page["pdf_page"] == 2
        page["ocr"].update(forced=forced, layer_similarity=91.4 if forced else None,
                           layer_chars=1830 if forced else None)  # fmt: skip
    with psycopg.connect(migrated_db) as conn:
        load_document(conn, data)
        config = conn.execute("SELECT processing_config FROM documents").fetchone()[0]
    assert config["force_ocr"] == [[2, 2]]
    assert all(flag is False for _, flag in review_flags(migrated_db))
