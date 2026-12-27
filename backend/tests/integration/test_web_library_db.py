"""Rutas de búsqueda, verificador y documentos (Paso API, tarea 3; CLAUDE.md §15).

Documentos sintéticos y, aparte, los dos libros de ``fixtures/``: la API debe dar exactamente lo
mismo que las funciones (criterio 4 del Paso API).
"""

import logging
import uuid
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient

from api.auth import create_processor_token, create_user, login
from api.db.config import connection_params
from api.db.load_json import load_document, read_document
from api.db.migrate import apply_migrations
from api.search.engine import search
from api.search.verify import verify
from api.web.app import create_app
from api.web.settings import Settings

pytestmark = pytest.mark.postgres

MIGRATIONS_DIR = Path(__file__).resolve().parents[3] / "db" / "migrations"
PW = "clave de prueba larga"

P1 = ("La reforma educativa de 1994 reorganizó el sistema escolar colombiano y fijó nuevos fines "
      "para la escuela pública. Los maestros recibieron la noticia con desconfianza.")  # fmt: skip
P2 = ("La evaluación de la calidad se convirtió desde entonces en una obsesión administrativa, "
      "medida con pruebas estandarizadas que pocas veces consultaron a los docentes.")  # fmt: skip


def _doc(make_document, doc_id, sha_char, pages, doubtful_page=None):
    data = make_document(sha256=sha_char * 64, doc_id=doc_id, n_pages=len(pages))
    data["chunks"] = []
    for i, text in enumerate(pages):
        page = data["pages"][i]
        page["clean"]["text"] = text
        if doubtful_page == i + 1:
            page["printed"] = {"page": "12", "value": 12, "style": "arabic", "confidence": "inferred",
                               "needs_review": True, "raw": "1 2", "source_line": None}  # fmt: skip
        n = i + 1
        data["chunks"].append({
            "chunk_id": f"{doc_id}-{n:05d}", "index": n, "text": text, "overlap_prev": 0,
            "pdf_page_start": n, "pdf_page_end": n,
            "printed_page_start": page["printed"]["page"], "printed_page_end": page["printed"]["page"],
            "printed_confidence_start": page["printed"]["confidence"],
            "printed_confidence_end": page["printed"]["confidence"],
            "page_spans": [{"pdf_page": n, "char_start": 0, "char_end": len(text), "line_start": 1, "line_end": 1}],
        })  # fmt: skip
    return data


def _client(url, **settings):
    with psycopg.connect(url) as conn:
        if not conn.execute("SELECT 1 FROM admin.users WHERE username = 'investigador'").fetchone():
            create_user(conn, "investigador", PW)
        token = login(conn, "investigador", PW).token
        _, proc = create_processor_token(conn, "investigador")
    client = TestClient(create_app(Settings(database=connection_params(url), **settings)))
    client.headers["Authorization"] = f"Bearer {token}"
    return client, proc


@pytest.fixture
def api(migrated_db, make_document):
    with psycopg.connect(migrated_db) as conn:
        load_document(conn, _doc(make_document, "DOC-100", "a", [P1, P2], doubtful_page=2))
        load_document(conn, _doc(make_document, "DOC-101", "b", ["Un documento sin nada en común."]))
        conn.execute("UPDATE documents SET title = 'Segundo documento' WHERE doc_id = 'DOC-101'")
    client, proc = _client(migrated_db)
    with client:
        yield client, proc


# --- Búsqueda -----------------------------------------------------------------------------------


def test_search_returns_hits_with_pages_and_highlights(api):
    client, _ = api
    r = client.get("/search", params={"q": "sistema escolar"})
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 1
    hit = body["hits"][0]
    assert hit["ref"] == "DOC-100-00001"
    assert hit["source"] == "exact" and hit["source_label"] == "coincidencia exacta"
    assert hit["page_label"] == "p. 11"
    assert hit["match_pages"][0] == {"pdf_page": 1, "printed_page": "11", "confidence": "high",
                                         "needs_review": False, "raw": "11", "is_sure": True, "label": "p. 11",
                                         "ocr_review": False}  # fmt: skip
    spans = [hit["text"][a:b] for a, b in hit["highlights"]]
    assert spans == ["sistema", "escolar"]


def test_a_doubtful_page_is_never_sure(api):
    client, _ = api
    hit = client.get("/search", params={"q": "obsesión administrativa"}).json()["hits"][0]
    page = hit["match_pages"][0]
    assert page["is_sure"] is False
    assert hit["page_label"] == "p. 12 (inferida; se leyó «1 2») · por verificar"


def test_search_options_and_approximate(api):
    client, _ = api
    r = client.get("/search", params={"q": "obsesion administratiba", "approximate": "false"}).json()
    assert r["hits"] == [] and r["approximate_total"] is None
    r = client.get("/search", params={"q": "obsesion administratiba"}).json()
    assert r["hits"][0]["source"] == "approximate" and r["hits"][0]["similarity"] > 0.6
    r = client.get("/search", params={"q": "reforma", "doc": ["doc-101"]}).json()
    assert r["doc_ids"] == ["DOC-101"] and r["hits"] == []


def test_search_says_whether_it_is_ranked(api):
    client, _ = api
    body = client.get("/search", params={"q": "reforma"}).json()
    assert body["ranked"] is True and body["order"] == "relevance" and body["order_label"] == "por relevancia"
    assert body["doc_counts"] == []
    assert body["total_is_upper_bound"] is False
    assert body["approximate_status"] == "done"  # un solo resultado: quedan puestos
    assert body["hits"][0]["score"] is not None


def test_too_many_matches_are_shown_unranked(migrated_db, make_document):
    # Umbral bajo (API_RANK_LIMIT): "calidad" está en los dos fragmentos.
    with psycopg.connect(migrated_db) as conn:
        load_document(conn, _doc(make_document, "DOC-100", "a", [P2, "Otra página sobre la calidad."]))
    client, _ = _client(migrated_db, rank_limit=1)
    with client:
        body = client.get("/search", params={"q": "calidad"}).json()
        assert body["ranked"] is False and body["order"] == "library"
        assert body["order_label"] == "sin ordenar por relevancia (alternando documentos)"
        assert body["total"] == 2
        assert body["doc_counts"] == [
            {"doc_id": "DOC-100", "title": None, "source_file": "sintetico.pdf", "count": 2}
        ]
        assert [h["score"] for h in body["hits"]] == [None, None]
        assert any(w.startswith('"calidad" aparece en 2 fragmentos') for w in body["warnings"])
    client, _ = _client(migrated_db, rank_limit=0)
    with client:
        assert client.get("/search", params={"q": "calidad"}).json()["ranked"] is True


def test_full_approximate_search_needs_a_document(api):
    client, _ = api
    r = client.get("/search", params={"q": "obsesion administratiba", "approximate_full": "true"})
    assert r.status_code == 400 and "elige uno o más documentos" in r.json()["error"]
    body = client.get("/search", params={"q": "obsesion administratiba", "approximate_full": "true",
                                         "doc": "DOC-100", "approximate": "false"}).json()  # fmt: skip
    assert body["approximate"] is True and body["approximate_status"] == "done"
    assert body["hits"][0]["source"] == "approximate"


def test_search_errors_are_in_spanish(api):
    client, _ = api
    only_excluded = client.get("/search", params={"q": "-reforma"})
    assert only_excluded.status_code == 400
    assert "exclusiones solas" in only_excluded.json()["error"]
    unknown = client.get("/search", params={"q": "reforma", "doc": "DOC-999"})
    assert unknown.status_code == 400 and "DOC-999" in unknown.json()["error"]
    too_many = client.get("/search", params={"q": "reforma", "limit": 201})
    assert too_many.status_code == 422
    assert too_many.json()["fields"] == [{"field": "query.limit", "problem": "debe ser como máximo 200"}]


def test_queries_and_quotes_do_not_reach_the_log(api, caplog):
    client, _ = api
    caplog.set_level(logging.DEBUG)
    client.get("/search", params={"q": "obsesión administrativa"})
    client.post("/verify", json={"quote": "pruebas estandarizadas que pocas veces consultaron"})
    server = "\n".join(r.getMessage() for r in caplog.records if not r.name.startswith("httpx"))  # el cliente de pruebas sí la registra
    assert "GET /search 200" in server and "POST /verify 200" in server
    assert "obsesi" not in server and "estandarizadas" not in server


# --- Verificador --------------------------------------------------------------------------------


def test_verify_finds_the_quote(api):
    client, _ = api
    r = client.post("/verify", json={"quote": "reorganizó el sistema escolar colombiano y fijó nuevos fines"})
    assert r.status_code == 200
    body = r.json()
    assert body["verdict"] == "coincide" and body["verdict_code"] == "match"
    assert body["uses_synonyms"] is False
    m = body["matches"][0]
    assert (m["doc_id"], m["page_label"], m["similarity"], m["verdict_code"]) == ("DOC-100", "p. 11", 100.0, "match")


def test_verify_not_found_gives_only_a_hint(api):
    client, _ = api
    body = client.post("/verify", json={"quote": "Los inspectores escolares visitaban las escuelas rurales"}).json()
    assert body["verdict_code"] == "not_found"
    assert body["matches"] == []


def test_verify_errors(api):
    client, _ = api
    assert client.post("/verify", json={"quote": "..."}).status_code == 400
    assert client.post("/verify", json={"quote": ""}).status_code == 422
    assert client.post("/verify", json={"quote": "x" * 20_001}).status_code == 422
    r = client.post("/verify", json={"quote": "reforma educativa", "doc_ids": ["DOC-999"]})
    assert r.status_code == 400 and "DOC-999" in r.json()["error"]


# --- Documentos ---------------------------------------------------------------------------------


def test_documents_list_and_detail(api):
    client, _ = api
    listed = client.get("/documents").json()
    assert listed["count"] == 2
    assert [d["doc_id"] for d in listed["documents"]] == ["DOC-100", "DOC-101"]
    assert listed["documents"][1]["title"] == "Segundo documento"
    assert listed["documents"][0]["has_pdf"] is False
    assert "text" not in listed["documents"][0]

    detail = client.get("/documents/doc-100").json()
    assert detail["doc_id"] == "DOC-100"
    assert detail["page_count"] == 2 and detail["chunk_count"] == 2
    assert detail["pages_to_review"] == [{"pdf_page": 2, "printed_page": "12", "confidence": "inferred", "raw": "1 2"}]
    assert "id" not in detail

    missing = client.get("/documents/DOC-999")
    assert missing.status_code == 404
    assert missing.json() == {"error": "No existe el documento DOC-999."}


def test_processor_token_cannot_read_the_library(api):
    client, proc = api
    headers = {"Authorization": f"Bearer {proc}"}
    for method, path, kw in (("GET", "/search", {"params": {"q": "reforma"}}), ("POST", "/verify", {"json": {"quote": "reforma"}}),
                             ("GET", "/documents", {}), ("GET", "/documents/DOC-100", {})):  # fmt: skip
        r = client.request(method, path, headers=headers, **kw)
        assert r.status_code == 403, path


# --- Con los libros: la API da lo mismo que las funciones (criterio 4) ---------------------------


@pytest.fixture(scope="module")
def books(pg_cluster, book_json):
    data = {name: read_document(book_json(name)) for name in ("respuestas", "oficio")}
    name = f"t_webbooks_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(pg_cluster.url(), autocommit=True) as admin:
        admin.execute(f"CREATE DATABASE \"{name}\" TEMPLATE template0 ENCODING 'UTF8'")
    url = pg_cluster.url(name)
    try:
        with psycopg.connect(url) as conn:
            apply_migrations(conn, MIGRATIONS_DIR)
            for d in data.values():
                load_document(conn, d)
        client, _ = _client(url)
        with client:
            yield client, url, data
    finally:
        with psycopg.connect(pg_cluster.url(), autocommit=True) as admin:
            admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


@pytest.mark.fixtures_required
def test_api_search_equals_the_function_with_the_books(books):
    client, url, data = books
    text = next(p for p in data["respuestas"]["pages"] if p["pdf_page"] == 40)["clean"]["text"]
    words = [w.strip("\"“”«»") for w in text.split()]
    words = [w for w in words if w and not w.startswith("-")]
    phrase = "«" + " ".join(words[len(words) // 2 : len(words) // 2 + 6]) + "»"
    queries = [phrase, "capital cultural", "campo -habitus", "Some Fonctions of Qualitative Analysis", "sociólogo"]
    with psycopg.connect(url) as conn:
        expected = {q: search(conn, q) for q in queries}
    for q in queries:
        body = client.get("/search", params={"q": q}).json()
        direct = expected[q]
        assert [h["ref"] for h in body["hits"]] == [h.ref for h in direct.hits], q
        assert [h["page_label"] for h in body["hits"]] == [h.page_label for h in direct.hits], q
        assert [h["source_label"] for h in body["hits"]] == [h.source for h in direct.hits], q
        assert (body["total"], body["approximate_total"]) == (direct.total, direct.approximate_total), q
    first = client.get("/search", params={"q": phrase}).json()["hits"][0]
    assert first["page_label"] == "p. 44" and first["match_pages"][0]["is_sure"] is True


@pytest.mark.fixtures_required
def test_api_verify_equals_the_function_with_the_books(books):
    client, url, _ = books
    quote = "Some Functions of Qualitative Analysis in Social Research"
    with psycopg.connect(url) as conn:
        direct = verify(conn, quote)
    body = client.post("/verify", json={"quote": quote}).json()
    assert body["verdict"] == direct.verdict
    assert [(m["doc_id"], m["page_label"], m["similarity"]) for m in body["matches"]] == [
        (m.doc_id, m.page_label, round(m.similarity, 1)) for m in direct.matches
    ]
    damaged = next(m for m in body["matches"] if "nunliiative" in m["passage"])
    assert damaged["page_label"] == "p. 59" and damaged["verdict_code"] == "partial"
