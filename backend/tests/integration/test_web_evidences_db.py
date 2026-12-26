"""Rutas de evidencias y listas (Paso 4, tarea 2; CLAUDE.md §16)."""

import psycopg
import pytest
from fastapi.testclient import TestClient

from api.auth import create_processor_token, create_user, login
from api.db.config import connection_params
from api.db.load_json import load_document
from api.web.app import create_app
from api.web.settings import Settings

pytestmark = pytest.mark.postgres

PW = "clave de prueba larga"
EXCERPT = "sobre la sociología reflexiva"
QUOTE = "Texto limpio de la página 2 sobre la sociología reflexiva y la evaluación."


@pytest.fixture
def setup(migrated_db, make_document):
    doc = make_document()
    doc["pages"][1]["printed"].update(confidence="inferred", raw="1 2")
    with psycopg.connect(migrated_db) as conn:
        load_document(conn, doc)
        conn.execute(
            "INSERT INTO theory_codes (code, position, category, minimum_evidence, code_when, do_not_code_when) "
            "VALUES ('PRB', 2, 'Cat B', 'mín B', 'sí B', 'no B'), ('TST', 1, 'Cat A', 'mín A', 'sí A', 'no A')"
        )
        conn.execute("INSERT INTO epistemic_risks (value, position) VALUES ('Segundo', 2), ('Primero', 1)")
        conn.execute(
            "INSERT INTO evidence_statuses (code, parent_code, position, category) VALUES "
            "('ES', NULL, 2, 'Estatuto ES'), ('ED', NULL, 1, 'Estatuto ED'), ('EC', NULL, 3, 'Estatuto EC'), "
            "('EC-T', 'EC', 4, 'Subtipo de EC: prueba temporal')"
        )
        create_user(conn, "investigador", PW)
        create_user(conn, "desarrollador", PW)
        tokens = {name: login(conn, name, PW).token for name in ("investigador", "desarrollador")}
        _, proc = create_processor_token(conn, "investigador")
    client = TestClient(create_app(Settings(database=connection_params(migrated_db)), store=None))
    with client:
        yield client, migrated_db, tokens, proc


def _h(token):
    return {"Authorization": f"Bearer {token}"}


def _save(client, token, **body):
    payload = {"doc_id": "DOC-900", "chunk_index": 1, "excerpt": EXCERPT}
    payload.update(body)
    return client.post("/evidences", json=payload, headers=_h(token))


def _audit(url, action):
    with psycopg.connect(url) as conn:
        return conn.execute(
            "SELECT username, detail FROM admin.audit_log WHERE action = %s ORDER BY id", (action,)
        ).fetchall()


ROUTES = [
    ("GET", "/lists", None),
    ("POST", "/evidences", {"doc_id": "DOC-900", "chunk_index": 1, "excerpt": EXCERPT}),
    ("POST", "/evidences/locate", {"doc_id": "DOC-900", "chunk_index": 1, "excerpt": EXCERPT}),
    ("GET", "/evidences", None),
    ("GET", "/evidences/EVID-001", None),
    ("PATCH", "/evidences/EVID-001", {"notes": "x"}),
    ("POST", "/evidences/EVID-001/discard", {"reason": "x"}),
    ("POST", "/evidences/EVID-001/restore", {}),
]


@pytest.mark.parametrize(("method", "path", "body"), ROUTES)
def test_routes_need_a_web_session(setup, method, path, body):
    client, url, _, proc = setup
    assert client.request(method, path, json=body).status_code == 401
    assert client.request(method, path, json=body, headers=_h(proc)).status_code == 403
    with psycopg.connect(url) as conn:
        assert conn.execute("SELECT count(*) FROM evidences").fetchone() == (0,)


# --- Listas ----------------------------------------------------------------------------------


def test_lists_give_the_matrix_values_in_order_with_the_code_texts(setup):
    client, _, tokens, _ = setup
    r = client.get("/lists", headers=_h(tokens["investigador"]))
    assert r.status_code == 200
    body = r.json()
    assert body["evidence_status"] == ["ED", "ES", "EC", "IR", "HP", "EN", "NA"]
    assert body["primary_source_consulted"] == ["No", "Parcial", "Sí"]
    assert body["verification_status"][-1] == "Requiere fuente primaria"
    assert body["support_strength"][0] == "E1 — Directa"
    assert body["hypotheses"] == [{"code": c, "label": None} for c in ("HP-G", "HP-01", "HP-02", "HP-03", "HP-04", "HP-05")]
    assert body["epistemic_risks"] == ["Primero", "Segundo"]
    assert [c["code"] for c in body["theory_codes"]] == ["TST", "PRB"]
    first = body["theory_codes"][0]
    assert (first["minimum_evidence"], first["code_when"], first["do_not_code_when"]) == ("mín A", "sí A", "no A")
    assert body["fields"]["claim"] == "Afirmación que sustenta u objeta"
    # Nombres de los estatutos (hoja 00), en el orden del manual; los subtipos sin su prefijo.
    assert body["evidence_statuses"] == [
        {"code": "ED", "label": "Estatuto ED", "parent_code": None},
        {"code": "ES", "label": "Estatuto ES", "parent_code": None},
        {"code": "EC", "label": "Estatuto EC", "parent_code": None},
        {"code": "EC-T", "label": "Prueba temporal", "parent_code": "EC"},
    ]


# --- Guardar ---------------------------------------------------------------------------------


def test_save_from_a_chunk(setup):
    client, url, tokens, _ = setup
    r = _save(client, tokens["investigador"], fields={"theory_code": "TST", "notes": "nota"})
    assert r.status_code == 201
    body = r.json()
    ev = body["evidence"]
    assert ev["evid_id"] == "EVID-001" and ev["doc_id"] == "DOC-900"
    assert ev["quote"] == EXCERPT and ev["page_locator"] == "p. 11"
    assert ev["pages"] == [{"pdf_page": 1, "printed_page": "11", "confidence": "high", "needs_review": False,
                            "raw": None, "is_sure": True, "label": "p. 11"}]  # fmt: skip
    assert ev["pages_are_sure"] is True
    assert (ev["theory_code"], ev["notes"], ev["verification_status"]) == ("TST", "nota", "Pendiente")
    assert ev["discarded"] is False
    assert body["warnings"] == []
    assert _audit(url, "evidence_saved") == [
        ("investigador", {"evid_id": "EVID-001", "doc_id": "DOC-900", "source": "chunk"})
    ]


def test_an_inferred_page_is_not_shown_as_sure(setup):
    client, _, tokens, _ = setup
    body = _save(client, tokens["investigador"], chunk_index=2).json()
    ev = body["evidence"]
    assert [p["is_sure"] for p in ev["pages"]] == [False]
    assert ev["pages_are_sure"] is False
    assert "inferida" in ev["page_locator"]
    assert body["warnings"]


def test_excerpt_not_in_the_chunk_is_400_and_saves_nothing(setup):
    client, url, tokens, _ = setup
    r = _save(client, tokens["investigador"], excerpt="esto no está en el fragmento")
    assert r.status_code == 400
    assert "no está en el fragmento" in r.json()["error"]
    assert _save(client, tokens["investigador"]).json()["evidence"]["evid_id"] == "EVID-001"


def test_the_position_chooses_between_repeated_excerpts(setup):
    client, _, tokens, _ = setup
    r = _save(client, tokens["investigador"], chunk_index=4, excerpt="la", start=0)
    assert r.status_code == 201


@pytest.mark.parametrize(
    ("body", "status"),
    [
        ({"doc_id": "DOC-900", "chunk_index": 99, "excerpt": EXCERPT}, 404),
        ({"doc_id": "DOC-777", "chunk_index": 1, "excerpt": EXCERPT}, 404),
        ({"doc_id": "DOC-777", "quote": QUOTE, "pdf_page": 2}, 404),
        ({"doc_id": "DOC-900"}, 400),
        ({"doc_id": "DOC-900", "chunk_index": 1, "excerpt": EXCERPT, "quote": QUOTE, "pdf_page": 2}, 400),
        ({"doc_id": "DOC-900", "chunk_index": 1}, 400),
        ({"doc_id": "DOC-900", "quote": QUOTE}, 400),
    ],
)
def test_bad_save_requests_are_explained_in_spanish(setup, body, status):
    client, _, tokens, _ = setup
    r = client.post("/evidences", json=body, headers=_h(tokens["investigador"]))
    assert r.status_code == status
    assert r.json()["error"]


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"evidence_status": "XX"}, "no está en la lista"),
        ({"quote": "otra"}, "se llena solo"),
        ({"color": "rojo"}, "Campo desconocido"),
        ({"notes": "x" * 20_001}, "demasiado largo"),
    ],
)
def test_invalid_fields_are_400(setup, fields, message):
    client, _, tokens, _ = setup
    r = _save(client, tokens["investigador"], fields=fields)
    assert r.status_code == 400
    assert message in r.json()["error"]


def test_non_text_field_values_are_422(setup):
    client, _, tokens, _ = setup
    assert _save(client, tokens["investigador"], fields={"notes": 5}).status_code == 422


def test_save_from_the_verifier(setup):
    client, url, tokens, _ = setup
    r = client.post("/evidences", json={"doc_id": "doc-900", "quote": QUOTE, "pdf_page": 2},
                    headers=_h(tokens["investigador"]))  # fmt: skip
    assert r.status_code == 201
    body = r.json()
    assert body["similarity"] >= 95
    assert body["evidence"]["pdf_page_start"] == 2 and body["evidence"]["quote"] == QUOTE
    assert _audit(url, "evidence_saved")[0][1]["source"] == "verifier"


def test_a_quote_that_is_not_found_is_400(setup):
    client, _, tokens, _ = setup
    r = client.post("/evidences", json={"doc_id": "DOC-900", "quote": "Nada de esto aparece en ningún lado.",
                                        "pdf_page": 2}, headers=_h(tokens["investigador"]))  # fmt: skip
    assert r.status_code == 400
    assert "no encontrada" in r.json()["error"]


# --- Consultar -------------------------------------------------------------------------------


def test_list_and_detail(setup):
    client, _, tokens, _ = setup
    h = _h(tokens["investigador"])
    _save(client, tokens["investigador"])
    _save(client, tokens["investigador"], chunk_index=2, excerpt="sociología")
    client.post("/evidences/EVID-001/discard", json={"reason": "duplicada"}, headers=h)

    active = client.get("/evidences", headers=h).json()
    assert active["count"] == 1 and [e["evid_id"] for e in active["evidences"]] == ["EVID-002"]
    every = client.get("/evidences", params={"include_discarded": "true"}, headers=h).json()
    assert [e["evid_id"] for e in every["evidences"]] == ["EVID-001", "EVID-002"]
    assert every["evidences"][0]["discarded"] is True
    assert client.get("/evidences", params={"doc": "DOC-900"}, headers=h).json()["count"] == 1
    r = client.get("/evidences", params={"doc": "DOC-777"}, headers=h)
    assert r.status_code == 400 and "DOC-777" in r.json()["error"]

    detail = client.get("/evidences/evid-001", headers=h).json()
    assert detail["evid_id"] == "EVID-001" and detail["discard_reason"] == "duplicada"
    assert [(x["action"], x["username"], x["detail"]) for x in detail["history"]] == [
        ("saved", "investigador", None),
        ("discarded", "investigador", "duplicada"),
    ]
    r = client.get("/evidences/EVID-777", headers=h)
    assert r.status_code == 404 and "EVID-777" in r.json()["error"]


# --- Editar ----------------------------------------------------------------------------------


def test_edit_records_who(setup):
    client, url, tokens, _ = setup
    _save(client, tokens["investigador"])
    r = client.patch("/evidences/EVID-001", json={"notes": "revisada", "hypothesis": "HP-01"},
                     headers=_h(tokens["desarrollador"]))  # fmt: skip
    assert r.status_code == 200
    body = r.json()
    assert body["changed"] == ["hypothesis", "notes"]
    assert (body["evidence"]["notes"], body["evidence"]["hypothesis"]) == ("revisada", "HP-01")
    assert body["warnings"] == []
    assert _audit(url, "evidence_edited") == [("desarrollador", {"evid_id": "EVID-001", "fields": ["hypothesis", "notes"]})]


@pytest.mark.parametrize("field", ["quote", "doc_id", "page_locator", "pdf_page_start"])
def test_traceability_is_not_edited(setup, field):
    client, _, tokens, _ = setup
    _save(client, tokens["investigador"])
    r = client.patch("/evidences/EVID-001", json={field: "x"}, headers=_h(tokens["investigador"]))
    assert r.status_code == 400
    assert "no se edita" in r.json()["error"]


def test_editing_an_exported_evidence_warns(setup):
    client, url, tokens, _ = setup
    _save(client, tokens["investigador"])
    with psycopg.connect(url) as conn:
        conn.execute("UPDATE evidences SET exported_at = now()")
    r = client.patch("/evidences/EVID-001", json={"notes": "cambio"}, headers=_h(tokens["investigador"]))
    assert r.json()["warnings"] == ["EVID-001 cambió después de exportarse: actualiza esa fila en tu matriz"]


def test_edit_errors(setup):
    client, _, tokens, _ = setup
    h = _h(tokens["investigador"])
    assert client.patch("/evidences/EVID-777", json={"notes": "x"}, headers=h).status_code == 404
    _save(client, tokens["investigador"])
    assert client.patch("/evidences/EVID-001", json={"notes": 3}, headers=h).status_code == 422
    assert client.patch("/evidences/EVID-001", json=["notes"], headers=h).status_code == 422


# --- Descartar y restaurar -------------------------------------------------------------------


def test_discard_and_restore(setup):
    client, url, tokens, _ = setup
    _save(client, tokens["investigador"])
    h = _h(tokens["desarrollador"])
    assert client.post("/evidences/EVID-001/discard", json={}, headers=h).status_code == 422
    r = client.post("/evidences/EVID-001/discard", json={"reason": "   "}, headers=h)
    assert r.status_code == 400 and "motivo" in r.json()["error"]
    r = client.post("/evidences/EVID-001/discard", json={"reason": "no sustenta"}, headers=h)
    assert r.status_code == 200 and r.json()["evidence"]["discarded"] is True
    r = client.post("/evidences/EVID-001/discard", json={"reason": "otra vez"}, headers=h)
    assert r.status_code == 400 and "ya está descartada" in r.json()["error"]
    r = client.post("/evidences/EVID-001/restore", json={"note": "sí sustenta"}, headers=h)
    assert r.status_code == 200 and r.json()["evidence"]["discarded"] is False
    r = client.post("/evidences/EVID-001/restore", json={}, headers=h)
    assert r.status_code == 400 and "no está descartada" in r.json()["error"]
    assert client.post("/evidences/EVID-777/discard", json={"reason": "x"}, headers=h).status_code == 404
    with psycopg.connect(url) as conn:
        rows = conn.execute("SELECT action, reason, username FROM evidence_events ORDER BY id").fetchall()
    assert rows == [("discard", "no sustenta", "desarrollador"), ("restore", "sí sustenta", "desarrollador")]
    assert [u for u, _ in _audit(url, "evidence_discarded")] == ["desarrollador"]
    assert [u for u, _ in _audit(url, "evidence_restored")] == ["desarrollador"]


def test_the_audit_log_never_keeps_the_quote_or_the_reason(setup):
    client, url, tokens, _ = setup
    h = _h(tokens["investigador"])
    _save(client, tokens["investigador"])
    client.patch("/evidences/EVID-001", json={"notes": "nota secreta"}, headers=h)
    client.post("/evidences/EVID-001/discard", json={"reason": "motivo privado"}, headers=h)
    with psycopg.connect(url) as conn:
        details = " ".join(str(d) for (d,) in conn.execute("SELECT detail FROM admin.audit_log"))
    for text in (EXCERPT, "nota secreta", "motivo privado"):
        assert text not in details


# --- Página exacta antes de guardar ----------------------------------------------------------


def _locate(client, token, **body):
    payload = {"doc_id": "DOC-900", "chunk_index": 1, "excerpt": EXCERPT}
    payload.update(body)
    return client.post("/evidences/locate", json=payload, headers=_h(token))


def test_locate_gives_the_page_without_saving_or_spending_an_evid_id(setup):
    client, url, tokens, _ = setup
    r = _locate(client, tokens["investigador"], doc_id="doc-900")
    assert r.status_code == 200
    body = r.json()
    assert body["page_label"] == "p. 11" and body["pages_are_sure"] is True
    assert [p["pdf_page"] for p in body["pages"]] == [1]
    assert body["exact_pages"] is True and body["warnings"] == []
    assert (body["doc_id"], body["chunk_index"]) == ("DOC-900", 1)
    assert body["excerpt"] == EXCERPT and body["end"] - body["start"] == len(EXCERPT)
    with psycopg.connect(url) as conn:
        assert conn.execute("SELECT count(*) FROM evidences").fetchone() == (0,)
        assert conn.execute("SELECT count(*) FROM admin.audit_log WHERE action LIKE 'evidence%'").fetchone() == (0,)
    assert _save(client, tokens["investigador"]).json()["evidence"]["evid_id"] == "EVID-001"


def test_locate_on_a_doubtful_page_is_never_sure(setup):
    client, _, tokens, _ = setup
    body = _locate(client, tokens["investigador"], chunk_index=2, excerpt="sociología").json()
    assert body["pages_are_sure"] is False
    assert [p["is_sure"] for p in body["pages"]] == [False]
    assert "inferida" in body["page_label"]
    assert any("Página dudosa" in w for w in body["warnings"])


@pytest.mark.parametrize(
    ("body", "status", "message"),
    [
        ({"excerpt": "esto no aparece"}, 400, "no está"),
        ({"chunk_index": 99}, 404, "fragmento 99"),
        ({"doc_id": "DOC-777"}, 404, "DOC-777"),
        ({"excerpt": "   "}, 400, "vacío"),
    ],
)
def test_locate_errors_are_explained_in_spanish(setup, body, status, message):
    client, _, tokens, _ = setup
    r = _locate(client, tokens["investigador"], **body)
    assert r.status_code == status
    assert message in r.json()["error"]


def test_locate_needs_chunk_and_excerpt(setup):
    client, _, tokens, _ = setup
    r = client.post("/evidences/locate", json={"doc_id": "DOC-900"}, headers=_h(tokens["investigador"]))
    assert r.status_code == 422


# --- Traza del verificador -------------------------------------------------------------------


def test_verifier_evidence_shows_the_quote_and_the_real_passage(setup):
    client, _, tokens, _ = setup
    h = _h(tokens["investigador"])
    saved = client.post("/evidences", json={"doc_id": "DOC-900", "quote": QUOTE, "pdf_page": 2}, headers=h).json()
    detail = client.get(f"/evidences/{saved['evidence']['evid_id']}", headers=h).json()
    assert detail["quote"] == QUOTE
    assert detail["verifier_passage"]
    assert detail["verifier_similarity"] == saved["similarity"]
    from_chunk = _save(client, tokens["investigador"]).json()["evidence"]
    assert (from_chunk["verifier_passage"], from_chunk["verifier_similarity"]) == (None, None)
