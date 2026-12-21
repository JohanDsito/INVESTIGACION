"""Migración 0002 (documents, pages, chunks) y carga con ``load_document`` (datos sintéticos)."""

import psycopg
import pytest
from psycopg.types.json import Jsonb

from api.db.load_json import LoadError, load_document

pytestmark = pytest.mark.postgres


def _load(url, data, **kwargs):
    with psycopg.connect(url) as conn:
        return load_document(conn, data, **kwargs)


def _one(url, sql, params=()):
    with psycopg.connect(url) as conn:
        return conn.execute(sql, params).fetchone()


# --- Carga -------------------------------------------------------------------------------------


def test_loads_document_pages_and_chunks(migrated_db, make_document):
    result = _load(migrated_db, make_document())

    assert (result.doc_id, result.pages, result.chunks, result.replaced) == ("DOC-900", 3, 4, False)
    assert _one(migrated_db, "SELECT count(*) FROM pages")[0] == 3
    assert _one(migrated_db, "SELECT count(*) FROM chunks")[0] == 4
    row = _one(
        migrated_db,
        "SELECT doc_id, source_file, sha256, page_count, schema_version, processor_version, "
        "processing_config->>'ocr_lang', printed_page_summary->>'high', manual_rules, matrix_extra "
        "FROM documents",
    )
    assert row == ("DOC-900", "sintetico.pdf", "a" * 64, 3, "1.0", "0.1.0", "spa+eng+fra", "3", [], {})


def test_pages_keep_printed_page_and_clean_text(migrated_db, make_document):
    _load(migrated_db, make_document())
    row = _one(
        migrated_db,
        "SELECT printed_page, printed_value, printed_style, printed_confidence, "
        "printed_needs_review, printed_raw, text_source, text_layer_status, clean_text "
        "FROM pages WHERE pdf_page = 2",
    )
    assert row[:8] == ("12", 12, "arabic", "high", False, "12", "pdf_text_layer", "text")
    assert row[8].startswith("Texto limpio de la página 2")


def test_chunk_crossing_pages_keeps_both_ends_and_spans(migrated_db, make_document):
    _load(migrated_db, make_document())
    row = _one(
        migrated_db,
        "SELECT pdf_page_start, pdf_page_end, printed_page_start, printed_page_end, "
        "printed_confidence_start, printed_confidence_end, jsonb_array_length(page_spans), "
        "page_spans->1->>'pdf_page' FROM chunks WHERE chunk_index = 4",
    )
    assert row == (1, 2, "11", "12", "high", "high", 2, "2")


def test_doc_id_option_overrides_the_json(migrated_db, make_document):
    assert _load(migrated_db, make_document(doc_id=None), doc_id="DOC-064").doc_id == "DOC-064"


def test_document_without_doc_id_is_refused(migrated_db, make_document):
    with pytest.raises(LoadError, match="--doc-id"):
        _load(migrated_db, make_document(doc_id=None))
    assert _one(migrated_db, "SELECT count(*) FROM documents")[0] == 0


@pytest.mark.parametrize("bad", ["DOC-1", "doc-001", "DOC-0A1", "EVID-001"])
def test_badly_formed_doc_id_is_refused(migrated_db, make_document, bad):
    with pytest.raises(LoadError, match="DOC_ID"):
        _load(migrated_db, make_document(), doc_id=bad)


def test_doc_id_from_1000_on_is_accepted(migrated_db, make_document):
    assert _load(migrated_db, make_document(), doc_id="DOC-1000").doc_id == "DOC-1000"


def test_same_pdf_twice_is_refused_without_replace(migrated_db, make_document):
    _load(migrated_db, make_document())
    with pytest.raises(LoadError, match="DOC-900"):
        _load(migrated_db, make_document())
    assert _one(migrated_db, "SELECT count(*) FROM documents")[0] == 1


def test_doc_id_already_used_by_another_pdf_is_refused(migrated_db, make_document):
    _load(migrated_db, make_document())
    with pytest.raises(LoadError, match="DOC-900"):
        _load(migrated_db, make_document(sha256="b" * 64))


def test_replace_swaps_pages_and_chunks_and_keeps_identity(migrated_db, make_document):
    first = _load(migrated_db, make_document(n_pages=3))
    with psycopg.connect(migrated_db) as conn:
        conn.execute("UPDATE documents SET title = 'Título puesto a mano'")
    second = _load(migrated_db, make_document(n_pages=2), replace=True)

    assert second.replaced and second.document_id == first.document_id
    assert (second.pages, second.chunks) == (2, 3)
    assert _one(migrated_db, "SELECT count(*) FROM pages")[0] == 2
    assert _one(migrated_db, "SELECT count(*) FROM chunks")[0] == 3
    assert _one(migrated_db, "SELECT doc_id, page_count, title FROM documents") == (
        "DOC-900", 2, "Título puesto a mano"
    )


def test_replace_cannot_change_the_doc_id(migrated_db, make_document):
    _load(migrated_db, make_document())
    with pytest.raises(LoadError, match="DOC-900"):
        _load(migrated_db, make_document(), doc_id="DOC-901", replace=True)


def test_invalid_structure_loads_nothing(migrated_db, make_document):
    data = make_document()
    data["chunks"][0]["pdf_page_end"] = 99
    with pytest.raises(LoadError, match="no es válido"):
        _load(migrated_db, data)
    assert _one(migrated_db, "SELECT count(*) FROM documents")[0] == 0


def test_value_rejected_by_the_database_loads_nothing(migrated_db, make_document):
    data = make_document()
    data["pages"][1]["printed"]["confidence"] = "alta"  # no es un valor del esquema
    with pytest.raises(LoadError, match="printed_confidence"):
        _load(migrated_db, data)
    assert _one(migrated_db, "SELECT count(*) FROM documents")[0] == 0


def test_deleting_a_document_deletes_its_pages_and_chunks(migrated_db, make_document):
    _load(migrated_db, make_document())
    with psycopg.connect(migrated_db) as conn:
        conn.execute("DELETE FROM documents")
    assert _one(migrated_db, "SELECT (SELECT count(*) FROM pages) + (SELECT count(*) FROM chunks)")[0] == 0


def test_updated_at_changes_on_update(migrated_db, make_document):
    _load(migrated_db, make_document())
    with psycopg.connect(migrated_db) as conn:
        before = conn.execute("SELECT updated_at FROM documents").fetchone()[0]
    with psycopg.connect(migrated_db) as conn:
        conn.execute("UPDATE documents SET title = 'otro'")
        after, created = conn.execute("SELECT updated_at, created_at FROM documents").fetchone()
    assert after > before and created <= before


# --- Restricciones de la base (inserciones directas, sin el cargador) -------------------------


@pytest.fixture
def loaded(migrated_db, make_document):
    _load(migrated_db, make_document())
    with psycopg.connect(migrated_db) as conn:
        doc = conn.execute("SELECT id FROM documents").fetchone()[0]
    return migrated_db, doc


def _rejects(url, sql, params, error=psycopg.errors.IntegrityError):
    with psycopg.connect(url) as conn:
        with pytest.raises(error):
            conn.execute(sql, params)


def _page_sql(**overrides):
    values = {
        "text_source": "ocr", "text_layer_status": "no_text", "printed_page": "50",
        "printed_value": 50, "printed_style": "arabic", "printed_confidence": "high",
        "printed_needs_review": False, "clean_text": "texto",
    }  # fmt: skip
    values.update(overrides)
    columns = ", ".join(values)
    marks = ", ".join(["%s"] * len(values))
    return f"INSERT INTO pages (document_id, pdf_page, {columns}) VALUES (%s, 40, {marks})", list(values.values())


@pytest.mark.parametrize(
    "overrides",
    [
        {"printed_confidence": "alta"},
        {"text_source": "scanner"},
        {"text_layer_status": "ok"},
        {"printed_style": "greek"},
        {"printed_confidence": "high", "printed_page": None, "printed_value": None, "printed_style": None},
        {"printed_confidence": "inferred", "printed_page": None, "printed_value": None, "printed_style": None},
        {"printed_confidence": "none"},  # sin número no puede llevar número
        {"printed_value": None},  # número impreso sin valor
    ],
)
def test_pages_reject_inconsistent_printed_data(loaded, overrides):
    url, doc = loaded
    sql, values = _page_sql(**overrides)
    _rejects(url, sql, [doc, *values])


@pytest.mark.parametrize(
    "overrides",
    [
        {"printed_confidence": "none", "printed_page": None, "printed_value": None, "printed_style": None},
        {"printed_confidence": "manual", "printed_page": None, "printed_value": None, "printed_style": None},
        {"printed_style": "roman", "printed_page": "xii", "printed_value": 12},
    ],
)
def test_pages_accept_valid_printed_data(loaded, overrides):
    url, doc = loaded
    sql, values = _page_sql(**overrides)
    with psycopg.connect(url) as conn:
        conn.execute(sql, [doc, *values])


def _chunk_sql(**overrides):
    values = {
        "chunk_index": 50, "text": "fragmento", "overlap_prev": 0, "pdf_page_start": 1,
        "pdf_page_end": 1, "printed_page_start": "11", "printed_page_end": "11",
        "printed_confidence_start": "high", "printed_confidence_end": "high",
        "page_spans": Jsonb([{"pdf_page": 1, "char_start": 0, "char_end": 9}]),
    }  # fmt: skip
    values.update(overrides)
    columns = ", ".join(values)
    marks = ", ".join(["%s"] * len(values))
    return f"INSERT INTO chunks (document_id, {columns}) VALUES (%s, {marks})", list(values.values())


@pytest.mark.parametrize(
    "overrides",
    [
        {"pdf_page_end": 9},  # página que no existe en el documento
        {"pdf_page_start": 3, "pdf_page_end": 2},
        {"chunk_index": 1},  # repetido
        {"text": ""},
        {"overlap_prev": -1},
        {"printed_confidence_end": "media"},
        {"page_spans": Jsonb({"pdf_page": 1})},
        {"page_spans": Jsonb([])},
    ],
)
def test_chunks_reject_invalid_rows(loaded, overrides):
    url, doc = loaded
    sql, values = _chunk_sql(**overrides)
    _rejects(url, sql, [doc, *values])


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("doc_id", "DOC-12"),
        ("sha256", "ABC"),
        ("page_count", 0),
        ("matrix_extra", Jsonb([1, 2])),
        ("manual_rules", Jsonb({"rules": []})),
    ],
)
def test_documents_reject_invalid_values(loaded, column, value):
    url, _ = loaded
    _rejects(url, f"UPDATE documents SET {column} = %s", [value])


def test_chunks_search_indexes_exist_and_are_used(loaded):
    url, _ = loaded
    with psycopg.connect(url) as conn:
        conn.execute("SET enable_seqscan = off")
        fts = "\n".join(
            r[0]
            for r in conn.execute(
                "EXPLAIN SELECT id FROM chunks WHERE es_tsvector(text) @@ es_tsquery('evaluaciones')"
            )
        )
        trgm = "\n".join(
            r[0]
            for r in conn.execute(
                "EXPLAIN SELECT id FROM chunks "
                "WHERE f_unaccent(lower(text)) OPERATOR(extensions.%) 'sociologia reflexiba'"
            )
        )
    assert "chunks_text_fts_idx" in fts
    assert "chunks_text_trgm_idx" in trgm
