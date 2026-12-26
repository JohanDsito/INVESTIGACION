"""Lógica de evidencias (Paso 4, tarea 1): guardar desde un fragmento o una cita verificada,
editar sin tocar la trazabilidad, descartar y restaurar, y quién hizo cada cosa."""

import psycopg
import pytest

from api.auth.accounts import create_user
from api.db.load_json import load_document
from api.evidences import (
    Actor,
    EvidenceError,
    EvidenceNotFound,
    discard,
    get_evidence,
    list_evidences,
    locate_in_chunk,
    restore,
    save_from_chunk,
    save_from_quote,
    update_evidence,
)

pytestmark = pytest.mark.postgres

PASSWORD = "contraseña-de-prueba-larga"


def _document(make_document):
    """DOC-900 de 3 páginas: la 2 inferida (se leyó «1 2») y la 3 por verificar."""
    doc = make_document()
    doc["pages"][1]["printed"].update(confidence="inferred", raw="1 2")
    doc["pages"][2]["printed"].update(needs_review=True)
    return doc


@pytest.fixture
def db(migrated_db, make_document):
    with psycopg.connect(migrated_db) as conn:
        load_document(conn, _document(make_document))
        conn.execute("INSERT INTO theory_codes (code, position) VALUES ('TST', 1), ('PRB', 2)")
        conn.execute("INSERT INTO epistemic_risks (value, position) VALUES ('Ninguno', 1), ('Riesgo de prueba', 2)")
        create_user(conn, "investigador", PASSWORD)
        create_user(conn, "desarrollador", PASSWORD)
    return migrated_db


@pytest.fixture
def conn(db):
    with psycopg.connect(db) as connection:
        yield connection


def _actor(conn, name):
    (user_id,) = conn.execute("SELECT id FROM admin.users WHERE username = %s", (name,)).fetchone()
    return Actor(user_id, name)


def _chunk(conn, index):
    return conn.execute("SELECT id, text FROM chunks WHERE chunk_index = %s", (index,)).fetchone()


def _audit(conn, action):
    return conn.execute(
        "SELECT username, user_id, detail FROM admin.audit_log WHERE action = %s ORDER BY id", (action,)
    ).fetchall()


# --- Guardar desde un fragmento --------------------------------------------------------------


def test_saving_an_excerpt_fills_the_traceability_by_itself(conn):
    inv = _actor(conn, "investigador")
    chunk_id, text = _chunk(conn, 1)
    saved = save_from_chunk(conn, inv, chunk_id, "sobre la sociología reflexiva")
    ev = saved.evidence
    (today,) = conn.execute("SELECT (now() AT TIME ZONE 'America/Bogota')::date").fetchone()
    assert ev.evid_id == "EVID-001"
    assert ev.doc_id == "DOC-900"
    assert ev.quote == "sobre la sociología reflexiva"
    assert (ev.pdf_page_start, ev.pdf_page_end) == (1, 1)
    assert [(p.printed_page, p.confidence, p.is_sure) for p in ev.pages] == [("11", "high", True)]
    assert ev.page_locator == "p. 11"
    assert ev.locator == "sintetico.pdf, PDF p. 1"
    assert ev.registered_on == today
    assert ev.verification_status == "Pendiente"
    assert ev.chunk_id == chunk_id
    assert saved.warnings == ()


def test_saving_records_who_without_the_quote(conn):
    inv = _actor(conn, "investigador")
    save_from_chunk(conn, inv, _chunk(conn, 1)[0], "sobre la sociología reflexiva")
    [(username, user_id, detail)] = _audit(conn, "evidence_saved")
    assert (username, user_id) == ("investigador", inv.user_id)
    assert detail == {"evid_id": "EVID-001", "doc_id": "DOC-900", "source": "chunk"}


def test_excerpt_that_crosses_pages_keeps_both_pages(conn):
    chunk_id, text = _chunk(conn, 4)  # cruza de la página 1 a la 2
    excerpt = text[10:30]
    ev = save_from_chunk(conn, _actor(conn, "investigador"), chunk_id, excerpt).evidence
    assert (ev.pdf_page_start, ev.pdf_page_end) == (1, 2)
    assert (ev.printed_page_start, ev.printed_page_end) == ("11", "12")
    assert (ev.printed_confidence_start, ev.printed_confidence_end) == ("high", "inferred")


def test_excerpt_gets_its_own_page_not_the_whole_chunks(conn):
    chunk_id, text = _chunk(conn, 4)
    ev = save_from_chunk(conn, _actor(conn, "investigador"), chunk_id, text[-15:]).evidence
    assert (ev.pdf_page_start, ev.pdf_page_end) == (2, 2)


def test_an_inferred_page_is_never_saved_as_sure_and_warns(conn):
    chunk_id, _ = _chunk(conn, 2)
    saved = save_from_chunk(conn, _actor(conn, "investigador"), chunk_id, "sociología reflexiva")
    ev = saved.evidence
    assert ev.page_locator == "p. 12 (inferida; se leyó «1 2»)"
    assert [p.is_sure for p in ev.pages] == [False]
    assert any("inferida" in w for w in saved.warnings)


def test_a_page_to_review_is_kept_as_to_review(conn):
    chunk_id, _ = _chunk(conn, 3)
    saved = save_from_chunk(conn, _actor(conn, "investigador"), chunk_id, "sociología reflexiva")
    ev = saved.evidence
    assert ev.printed_needs_review is True
    assert ev.page_locator == "p. 13 · por verificar"
    assert [p.is_sure for p in ev.pages] == [False]
    assert any("por verificar" in w for w in saved.warnings)
    again = get_evidence(conn, ev.evid_id)
    assert [p.is_sure for p in again.pages] == [False]


def test_excerpt_not_in_the_chunk_is_not_saved_and_spends_no_evid_id(conn):
    inv = _actor(conn, "investigador")
    chunk_id, _ = _chunk(conn, 1)
    with pytest.raises(EvidenceError, match="no está en el fragmento"):
        save_from_chunk(conn, inv, chunk_id, "una frase que no está")
    conn.rollback()
    assert conn.execute("SELECT count(*) FROM evidences").fetchone()[0] == 0
    assert save_from_chunk(conn, inv, chunk_id, "sociología").evidence.evid_id == "EVID-001"


def test_unknown_chunk_is_not_found(conn):
    with pytest.raises(EvidenceNotFound):
        save_from_chunk(conn, _actor(conn, "investigador"), 999_999, "texto")


def test_fields_chosen_by_the_researcher_are_saved(conn):
    fields = {
        "evidence_status": "ED", "primary_source_consulted": "Sí", "claim": "La calidad se mide",
        "theory_code": "TST", "hypothesis": "HP-02", "contrast_doc_id": "DOC-012",
        "verification_status": "Verificada", "support_strength": "E1 — Directa",
        "epistemic_risk": "Riesgo de prueba", "notes": "revisar contexto",
    }  # fmt: skip
    ev = save_from_chunk(conn, _actor(conn, "investigador"), _chunk(conn, 1)[0], "sociología", fields).evidence
    for key, value in fields.items():
        assert getattr(ev, key) == value


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("evidence_status", "XX", "Estatuto de evidencia"),
        ("support_strength", "E1 - Directa", "Fuerza de sustentación"),  # guion corto
        ("verification_status", "Lista", "Estatus de verificación"),
        ("primary_source_consulted", "Si", "Fuente primaria consultada"),
        ("theory_code", "NOEXISTE", "Código teórico"),
        ("epistemic_risk", "Otro", "Riesgo epistemológico"),
        ("hypothesis", "HP-09", "Hipótesis"),
        ("contrast_doc_id", "DOC-1", "DOC_ID de contraste"),
        ("registered_on", "31/12/2026", "Fecha de registro"),
    ],
)
def test_invalid_values_are_rejected_in_spanish(conn, field, value, message):
    with pytest.raises(EvidenceError, match=message):
        save_from_chunk(conn, _actor(conn, "investigador"), _chunk(conn, 1)[0], "sociología", {field: value})


@pytest.mark.parametrize("field", ["quote", "doc_id", "page_locator", "pdf_page_start", "printed_page_end", "evid_id"])
def test_traceability_fields_are_not_chosen_by_hand(conn, field):
    with pytest.raises(EvidenceError, match="se llena solo|no se elige"):
        save_from_chunk(conn, _actor(conn, "investigador"), _chunk(conn, 1)[0], "sociología", {field: "x"})


def test_unknown_field_is_rejected(conn):
    with pytest.raises(EvidenceError, match="color"):
        save_from_chunk(conn, _actor(conn, "investigador"), _chunk(conn, 1)[0], "sociología", {"color": "rojo"})


def test_empty_text_means_empty_field(conn):
    ev = save_from_chunk(
        conn, _actor(conn, "investigador"), _chunk(conn, 1)[0], "sociología", {"claim": "   ", "theory_code": ""}
    ).evidence
    assert (ev.claim, ev.theory_code) == (None, None)


# --- Guardar desde una aparición del verificador ---------------------------------------------


QUOTE = "Texto limpio de la página 2 sobre la sociología reflexiva y la evaluación."


def test_saving_from_the_verifier_uses_the_chosen_occurrences_pages(conn):
    saved = save_from_quote(conn, _actor(conn, "investigador"), "DOC-900", QUOTE, pdf_page=2)
    ev = saved.evidence
    assert ev.quote == QUOTE
    assert (ev.pdf_page_start, ev.printed_page_start, ev.printed_confidence_start) == (2, "12", "inferred")
    assert ev.chunk_id is None
    assert saved.similarity >= 95
    [(_, _, detail)] = _audit(conn, "evidence_saved")
    assert detail["source"] == "verifier" and detail["similarity"] == saved.similarity


REPEATED = "El capital escolar depende del origen social de los estudiantes."
FILLER = ["La historia del sistema educativo colombiano", "Los maestros rurales y sus condiciones",
          "Las pruebas estandarizadas del Estado", "La financiación pública de las universidades",
          "El currículo nacional y sus reformas", "La deserción en la educación media"]  # fmt: skip


def _far_apart_document(make_document):
    """DOC-901 de 6 páginas distintas; la misma frase en la PDF 1 y en la PDF 6."""
    doc = make_document(sha256="b" * 64, doc_id="DOC-901", n_pages=6)
    for n, page in enumerate(doc["pages"], start=1):
        text = f"{FILLER[n - 1]} en la página {n}." + (f" {REPEATED}" if n in (1, 6) else "")
        page["clean"]["text"] = text
        page["lines"][1]["text"] = text
        chunk = doc["chunks"][n - 1]
        chunk["text"] = text
        chunk["page_spans"][0]["char_end"] = len(text)
    doc["chunks"] = doc["chunks"][:6]  # sin el fragmento que cruza de página
    return doc


def test_occurrence_on_another_page_of_the_same_document_can_be_chosen(conn, make_document):
    load_document(conn, _far_apart_document(make_document))
    inv = _actor(conn, "investigador")
    assert save_from_quote(conn, inv, "DOC-901", REPEATED, pdf_page=1).evidence.pdf_page_start == 1
    assert save_from_quote(conn, inv, "DOC-901", REPEATED, pdf_page=6).evidence.pdf_page_start == 6


def test_a_partial_match_is_saved_with_a_warning_to_review(conn):
    quote = QUOTE.replace("sociología reflexiva", "sociología de la reflexión")
    saved = save_from_quote(conn, _actor(conn, "investigador"), "DOC-900", quote, pdf_page=2)
    assert 75 <= saved.similarity < 95
    assert any("revisar" in w for w in saved.warnings)
    # el parecido, con coma decimal (como en la interfaz y en los comandos): «93,0 %», no «93.0 %»
    expected = f"{saved.similarity:.1f} %".replace(".", ",")
    assert any(expected in w for w in saved.warnings), saved.warnings


def test_a_quote_that_is_not_found_is_not_saved(conn):
    with pytest.raises(EvidenceError, match="no encontrada"):
        save_from_quote(conn, _actor(conn, "investigador"), "DOC-900", "Una frase inventada que no aparece.", pdf_page=2)


def test_a_page_without_that_occurrence_is_rejected(conn):
    with pytest.raises(EvidenceError, match="PDF 9"):
        save_from_quote(conn, _actor(conn, "investigador"), "DOC-900", QUOTE, pdf_page=9)


def test_unknown_document_is_not_found(conn):
    with pytest.raises(EvidenceNotFound, match="DOC-777"):
        save_from_quote(conn, _actor(conn, "investigador"), "DOC-777", QUOTE, pdf_page=2)


# --- Editar ----------------------------------------------------------------------------------


def _saved(conn, name="investigador"):
    return save_from_chunk(conn, _actor(conn, name), _chunk(conn, 1)[0], "sociología reflexiva").evidence


def test_editing_changes_the_fields_and_records_who_and_which(conn):
    ev = _saved(conn)
    dev = _actor(conn, "desarrollador")
    result = update_evidence(conn, dev, ev.evid_id, {"notes": "nueva nota", "theory_code": "PRB", "claim": "x"})
    assert (result.evidence.notes, result.evidence.theory_code, result.evidence.claim) == ("nueva nota", "PRB", "x")
    assert result.warnings == ()
    [(username, user_id, detail)] = _audit(conn, "evidence_edited")
    assert (username, user_id) == ("desarrollador", dev.user_id)
    assert detail == {"evid_id": "EVID-001", "fields": ["claim", "notes", "theory_code"]}


def test_editing_without_changes_records_nothing(conn):
    ev = _saved(conn)
    result = update_evidence(conn, _actor(conn, "investigador"), ev.evid_id, {"notes": None})
    assert result.changed == ()
    assert _audit(conn, "evidence_edited") == []


@pytest.mark.parametrize(
    "field", ["quote", "doc_id", "page_locator", "pdf_page_start", "pdf_page_end", "printed_page_start",
              "printed_confidence_end", "printed_needs_review", "evid_id", "chunk_id", "exported_at"]
)  # fmt: skip
def test_quote_doc_id_and_pages_are_not_edited(conn, field):
    ev = _saved(conn)
    with pytest.raises(EvidenceError, match="no se edita"):
        update_evidence(conn, _actor(conn, "investigador"), ev.evid_id, {field: "x"})


def test_editing_an_exported_evidence_warns_to_update_the_matrix(conn):
    ev = _saved(conn)
    conn.execute("UPDATE evidences SET exported_at = now()")
    result = update_evidence(conn, _actor(conn, "investigador"), ev.evid_id, {"notes": "cambio"})
    assert result.warnings == ("EVID-001 cambió después de exportarse: actualiza esa fila en tu matriz",)


def test_a_discarded_evidence_is_restored_before_editing(conn):
    ev = _saved(conn)
    discard(conn, _actor(conn, "investigador"), ev.evid_id, "duplicada")
    with pytest.raises(EvidenceError, match="restáurala"):
        update_evidence(conn, _actor(conn, "investigador"), ev.evid_id, {"notes": "x"})


def test_editing_a_missing_evidence_is_not_found(conn):
    with pytest.raises(EvidenceNotFound, match="EVID-777"):
        update_evidence(conn, _actor(conn, "investigador"), "EVID-777", {"notes": "x"})


def test_invalid_values_are_rejected_when_editing_too(conn):
    ev = _saved(conn)
    with pytest.raises(EvidenceError, match="Estatus de verificación"):
        update_evidence(conn, _actor(conn, "investigador"), ev.evid_id, {"verification_status": None})


# --- Descartar y restaurar -------------------------------------------------------------------


def test_discard_requires_a_reason_and_records_who(conn):
    ev = _saved(conn)
    dev = _actor(conn, "desarrollador")
    with pytest.raises(EvidenceError, match="motivo"):
        discard(conn, dev, ev.evid_id, "  ")
    result = discard(conn, dev, ev.evid_id, "  la cita no sustenta  ")
    assert result.evidence.discard_reason == "la cita no sustenta"
    assert result.warnings == ()
    events = conn.execute("SELECT action, reason, user_id, username FROM evidence_events").fetchall()
    assert events == [("discard", "la cita no sustenta", dev.user_id, "desarrollador")]
    [(username, _, detail)] = _audit(conn, "evidence_discarded")
    assert (username, detail) == ("desarrollador", {"evid_id": "EVID-001"})


def test_discarding_an_exported_evidence_warns(conn):
    ev = _saved(conn)
    conn.execute("UPDATE evidences SET exported_at = now()")
    result = discard(conn, _actor(conn, "investigador"), ev.evid_id, "refutada")
    assert result.warnings == ("EVID-001 fue descartada: actualiza esa fila en tu matriz",)


def test_restore_records_who_and_the_note(conn):
    ev = _saved(conn)
    inv = _actor(conn, "investigador")
    discard(conn, inv, ev.evid_id, "parecía duplicada")
    result = restore(conn, inv, ev.evid_id, "no lo era")
    assert result.evidence.discarded_at is None
    last = conn.execute("SELECT action, reason, username FROM evidence_events ORDER BY id DESC LIMIT 1").fetchone()
    assert last == ("restore", "no lo era", "investigador")
    assert [u for u, _, _ in _audit(conn, "evidence_restored")] == ["investigador"]


def test_discard_and_restore_errors_are_in_spanish(conn):
    ev = _saved(conn)
    inv = _actor(conn, "investigador")
    with pytest.raises(EvidenceError, match="no está descartada"):
        restore(conn, inv, ev.evid_id)
    discard(conn, inv, ev.evid_id, "motivo")
    with pytest.raises(EvidenceError, match="ya está descartada"):
        discard(conn, inv, ev.evid_id, "otra vez")
    with pytest.raises(EvidenceNotFound, match="EVID-777"):
        discard(conn, inv, "EVID-777", "motivo")


# --- Consultar -------------------------------------------------------------------------------


def test_list_shows_active_by_default_and_discarded_on_request(conn):
    first, second = _saved(conn), _saved(conn)
    discard(conn, _actor(conn, "investigador"), first.evid_id, "duplicada")
    assert [e.evid_id for e in list_evidences(conn)] == [second.evid_id]
    assert [e.evid_id for e in list_evidences(conn, include_discarded=True)] == [first.evid_id, second.evid_id]
    assert [e.evid_id for e in list_evidences(conn, doc_id="DOC-900")] == [second.evid_id]
    assert list_evidences(conn, doc_id="DOC-901") == []


def test_history_says_who_did_what_and_when_in_order(conn):
    ev = _saved(conn, "investigador")
    update_evidence(conn, _actor(conn, "desarrollador"), ev.evid_id, {"notes": "x"})
    discard(conn, _actor(conn, "desarrollador"), ev.evid_id, "duplicada")
    restore(conn, _actor(conn, "investigador"), ev.evid_id)
    history = get_evidence(conn, ev.evid_id, with_history=True).history
    assert [(h.action, h.username, h.detail) for h in history] == [
        ("saved", "investigador", None),
        ("edited", "desarrollador", "notes"),
        ("discarded", "desarrollador", "duplicada"),
        ("restored", "investigador", None),
    ]
    assert all(a.at <= b.at for a, b in zip(history, history[1:]))


def test_get_missing_evidence_is_not_found(conn):
    with pytest.raises(EvidenceNotFound, match="EVID-777"):
        get_evidence(conn, "EVID-777")


# --- Traza del verificador (decisión del 26 dic. 2026) ----------------------------------------


def test_saving_from_the_verifier_keeps_the_real_passage_and_its_similarity(conn):
    saved = save_from_quote(conn, _actor(conn, "investigador"), "DOC-900", QUOTE, pdf_page=2)
    ev = saved.evidence
    assert ev.quote == QUOTE  # lo que escribió el investigador
    page_text = conn.execute("SELECT clean_text FROM pages WHERE pdf_page = 2").fetchone()[0]
    assert ev.verifier_passage and " ".join(ev.verifier_passage.split()) in " ".join(page_text.split())
    assert float(ev.verifier_similarity) == saved.similarity
    [(_, _, detail)] = _audit(conn, "evidence_saved")
    assert ev.verifier_passage not in str(detail)  # el registro no guarda texto del documento


def test_saving_from_a_chunk_has_no_verifier_trace(conn):
    chunk_id, _ = _chunk(conn, 1)
    ev = save_from_chunk(conn, _actor(conn, "investigador"), chunk_id, "sobre la sociología reflexiva").evidence
    assert (ev.verifier_passage, ev.verifier_similarity) == (None, None)


@pytest.mark.parametrize("field", ["verifier_passage", "verifier_similarity"])
def test_the_verifier_trace_is_not_edited_or_chosen(conn, field):
    saved = save_from_quote(conn, _actor(conn, "investigador"), "DOC-900", QUOTE, pdf_page=2)
    with pytest.raises(EvidenceError, match="no se edita"):
        update_evidence(conn, _actor(conn, "investigador"), saved.evidence.evid_id, {field: "x"})
    with pytest.raises(EvidenceError, match="se llena solo"):
        save_from_chunk(conn, _actor(conn, "investigador"), _chunk(conn, 1)[0], "sociología", {field: "x"})


# --- Página exacta antes de guardar (POST /evidences/locate) -----------------------------------


def _counter(conn):
    return conn.execute("SELECT last_value FROM id_counters WHERE kind = 'EVID'").fetchone()[0]


def test_locate_gives_the_excerpts_pages_without_saving(conn):
    chunk_id, _ = _chunk(conn, 1)
    before = _counter(conn)
    found = locate_in_chunk(conn, chunk_id, "sobre la sociología reflexiva")
    assert [p.pdf_page for p in found.excerpt.pages] == [1]
    assert found.page_label == "p. 11"
    assert found.excerpt.exact_pages is True and found.warnings == ()
    assert _counter(conn) == before  # no gasta EVID_ID
    assert conn.execute("SELECT count(*) FROM evidences").fetchone() == (0,)
    assert _audit(conn, "evidence_saved") == []


def test_locate_warns_about_a_doubtful_page_like_saving_does(conn):
    chunk_id, _ = _chunk(conn, 2)
    found = locate_in_chunk(conn, chunk_id, "sociología")
    assert [p.is_sure for p in found.excerpt.pages] == [False]
    assert "inferida" in found.page_label
    assert any("Página dudosa" in w for w in found.warnings)
    saved = save_from_chunk(conn, _actor(conn, "investigador"), chunk_id, "sociología")
    assert saved.warnings == found.warnings
    assert saved.evidence.page_locator == found.page_label


def test_locate_refuses_an_excerpt_that_is_not_in_the_chunk(conn):
    chunk_id, _ = _chunk(conn, 1)
    before = _counter(conn)
    with pytest.raises(EvidenceError):
        locate_in_chunk(conn, chunk_id, "esto no está en el fragmento")
    assert _counter(conn) == before
    with pytest.raises(EvidenceNotFound):
        locate_in_chunk(conn, 999_999, "sociología")
