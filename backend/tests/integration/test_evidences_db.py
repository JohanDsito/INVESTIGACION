"""Migración 0004: evidencias (hoja 09), códigos, riesgos, hipótesis; descartar y restaurar."""

from datetime import date

import psycopg
import pytest

from api.db.load_json import load_document

pytestmark = pytest.mark.postgres


@pytest.fixture
def db(migrated_db, make_document):
    """Base con un documento sintético (DOC-900), dos códigos y dos riesgos inventados."""
    with psycopg.connect(migrated_db) as conn:
        load_document(conn, make_document())
        conn.execute(
            "INSERT INTO theory_codes (code, position) VALUES ('TST', 1), ('PRB', 2)"
        )
        conn.execute(
            "INSERT INTO epistemic_risks (value, position) VALUES ('Ninguno', 1), ('Riesgo de prueba', 2)"
        )
    return migrated_db


def _doc(conn):
    return conn.execute("SELECT id FROM documents WHERE doc_id = 'DOC-900'").fetchone()[0]


def add_evidence(conn, **fields) -> str:
    values = {"document_id": _doc(conn), "quote": "la sociología reflexiva"}
    values.update(fields)
    columns = ", ".join(values)
    marks = ", ".join(["%s"] * len(values))
    return conn.execute(
        f"INSERT INTO evidences ({columns}) VALUES ({marks}) RETURNING evid_id", list(values.values())
    ).fetchone()[0]


def _scalar(url, sql, params=()):
    with psycopg.connect(url) as conn:
        return conn.execute(sql, params).fetchone()[0]


# --- Alta y valores de las listas ----------------------------------------------------------


def test_new_evidence_gets_the_next_evid_id_and_defaults(db):
    with psycopg.connect(db) as conn:
        first, second = add_evidence(conn), add_evidence(conn)
        row = conn.execute(
            "SELECT verification_status, registered_on, discarded_at, exported_at FROM evidences "
            "WHERE evid_id = 'EVID-001'"
        ).fetchone()
    assert (first, second) == ("EVID-001", "EVID-002")
    assert row == ("Pendiente", date.today(), None, None)


def test_every_column_of_sheet_09_has_a_field(db):
    sheet_09 = {
        "EVID_ID": "evid_id", "DOC_ID": "document_id", "Fecha de registro": "registered_on",
        "Estatuto de evidencia": "evidence_status", "Fuente primaria consultada": "primary_source_consulted",
        "Cita / extracto probatorio": "quote", "Página / párrafo": "page_locator",
        "Afirmación que sustenta u objeta": "claim", "Código teórico relacionado": "theory_code",
        "Hipótesis relacionada": "hypothesis", "DOC_ID de contraste": "contrast_doc_id",
        "Estatus de verificación": "verification_status", "Fuerza de sustentación": "support_strength",
        "Riesgo epistemológico": "epistemic_risk", "Localizador / URL / archivo": "locator",
        "Observaciones": "notes",
    }  # fmt: skip
    with psycopg.connect(db) as conn:
        columns = {
            r[0]
            for r in conn.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name = 'evidences'"
            )
        }
    assert set(sheet_09.values()) <= columns
    assert "document_title" not in columns  # "Documento" es fórmula en la hoja 09: no se guarda


@pytest.mark.parametrize(
    ("column", "values"),
    [
        ("evidence_status", ["ED", "ES", "EC", "IR", "HP", "EN", "NA"]),
        ("primary_source_consulted", ["No", "Parcial", "Sí"]),
        ("verification_status",
         ["Pendiente", "Verificada", "Contrastada", "Refutada", "Requiere fuente primaria"]),
        ("support_strength",
         ["E1 — Directa", "E2 — Convergente", "E3 — Inferencia relacional", "E4 — Hipótesis abierta"]),
        ("hypothesis", ["HP-G", "HP-01", "HP-02", "HP-03", "HP-04", "HP-05"]),
    ],
)  # fmt: skip
def test_accepts_exactly_the_values_of_sheet_12(db, column, values):
    with psycopg.connect(db) as conn:
        for value in values:
            add_evidence(conn, **{column: value})


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("evidence_status", "XX"),
        ("evidence_status", "ed"),
        ("primary_source_consulted", "Si"),  # sin tilde
        ("verification_status", "pendiente"),
        ("support_strength", "E1 - Directa"),  # guion corto en lugar de U+2014
        ("support_strength", "E1"),
        ("hypothesis", "HP-06"),
        ("theory_code", "NOEXISTE"),
        ("epistemic_risk", "Riesgo inventado"),
        ("contrast_doc_id", "DOC-7"),
        ("quote", ""),
    ],
)
def test_rejects_values_outside_the_lists(db, column, value):
    with psycopg.connect(db) as conn:
        with pytest.raises(psycopg.errors.IntegrityError):
            add_evidence(conn, **{column: value})


def test_theory_code_and_risk_are_optional_and_point_to_their_tables(db):
    with psycopg.connect(db) as conn:
        add_evidence(conn)  # sin código ni riesgo
        add_evidence(conn, theory_code="TST", epistemic_risk="Riesgo de prueba")


def test_contrast_doc_id_may_be_a_document_only_in_the_matrix(db):
    with psycopg.connect(db) as conn:
        add_evidence(conn, contrast_doc_id="DOC-012")  # no está cargado en la base


def test_document_is_required(db):
    with psycopg.connect(db) as conn:
        with pytest.raises(psycopg.errors.NotNullViolation):
            conn.execute("INSERT INTO evidences (quote) VALUES ('x')")


# --- Trazabilidad y reprocesamiento ----------------------------------------------------------


def test_reprocessing_keeps_the_evidence_and_its_page_snapshot(db, make_document):
    with psycopg.connect(db) as conn:
        chunk = conn.execute("SELECT id FROM chunks WHERE chunk_index = 2").fetchone()[0]
        add_evidence(
            conn, chunk_id=chunk, pdf_page_start=2, pdf_page_end=2, printed_page_start="12",
            printed_page_end="12", printed_confidence_start="high", printed_confidence_end="high",
        )  # fmt: skip
    with psycopg.connect(db) as conn:
        load_document(conn, make_document(), replace=True)
    with psycopg.connect(db) as conn:
        row = conn.execute(
            "SELECT chunk_id, pdf_page_start, printed_page_start, printed_confidence_start, quote "
            "FROM evidences WHERE evid_id = 'EVID-001'"
        ).fetchone()
    assert row == (None, 2, "12", "high", "la sociología reflexiva")


def test_snapshot_pages_must_be_in_order(db):
    with psycopg.connect(db) as conn:
        with pytest.raises(psycopg.errors.CheckViolation):
            add_evidence(conn, pdf_page_start=3, pdf_page_end=2)
    with psycopg.connect(db) as conn:
        with pytest.raises(psycopg.errors.CheckViolation):
            add_evidence(conn, printed_confidence_start="alta")


def test_a_document_with_evidences_cannot_be_deleted(db):
    with psycopg.connect(db) as conn:
        add_evidence(conn)
        conn.execute("SELECT discard_evidence('EVID-001', 'no sirve')")
    with psycopg.connect(db) as conn:
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            conn.execute("DELETE FROM documents")


def test_evidences_are_never_deleted(db):
    with psycopg.connect(db) as conn:
        add_evidence(conn)
    with psycopg.connect(db) as conn:
        with pytest.raises(psycopg.errors.RaiseException, match="no se borran"):
            conn.execute("DELETE FROM evidences")


def test_updated_at_changes_on_update(db):
    with psycopg.connect(db) as conn:
        add_evidence(conn)
    before = _scalar(db, "SELECT updated_at FROM evidences")
    with psycopg.connect(db) as conn:
        conn.execute("UPDATE evidences SET notes = 'revisada'")
    assert _scalar(db, "SELECT updated_at FROM evidences") > before


# --- EVID_ID -----------------------------------------------------------------------------------


def test_manual_evid_id_above_the_counter_raises_it(db):
    with psycopg.connect(db) as conn:
        add_evidence(conn, evid_id="EVID-040")
        assert add_evidence(conn) == "EVID-041"


def test_manual_evid_id_in_use_is_rejected_in_spanish(db):
    with psycopg.connect(db) as conn:
        add_evidence(conn)
    with psycopg.connect(db) as conn:
        with pytest.raises(psycopg.errors.UniqueViolation, match="EVID-001 ya está en uso"):
            add_evidence(conn, evid_id="EVID-001")


def test_manual_evid_id_of_a_discarded_evidence_is_rejected_in_spanish(db):
    with psycopg.connect(db) as conn:
        add_evidence(conn)
        conn.execute("SELECT discard_evidence('EVID-001', 'cita mal transcrita')")
    with psycopg.connect(db) as conn:
        with pytest.raises(
            psycopg.errors.UniqueViolation, match="EVID-001 pertenece a una evidencia descartada"
        ) as info:
            add_evidence(conn, evid_id="EVID-001")
    assert "cita mal transcrita" in str(info.value)


def test_evid_id_cannot_be_changed(db):
    with psycopg.connect(db) as conn:
        add_evidence(conn)
    with psycopg.connect(db) as conn:
        with pytest.raises(psycopg.errors.RaiseException, match="EVID_ID no se cambia"):
            conn.execute("UPDATE evidences SET evid_id = 'EVID-099'")


def test_badly_formed_evid_id_is_rejected(db):
    with psycopg.connect(db) as conn:
        with pytest.raises(psycopg.errors.CheckViolation):
            add_evidence(conn, evid_id="EVID-7")


# --- Descartar y restaurar -------------------------------------------------------------------


def _events(url):
    with psycopg.connect(url) as conn:
        return conn.execute(
            "SELECT e.action, e.reason FROM evidence_events e "
            "JOIN evidences v ON v.id = e.evidence_id WHERE v.evid_id = 'EVID-001' ORDER BY e.id"
        ).fetchall()


def test_discard_marks_the_evidence_and_records_the_decision(db):
    with psycopg.connect(db) as conn:
        add_evidence(conn)
        conn.execute("SELECT discard_evidence('EVID-001', '  La cita no sustenta la afirmación  ')")
        row = conn.execute(
            "SELECT discarded_at IS NOT NULL, discard_reason FROM evidences WHERE evid_id = 'EVID-001'"
        ).fetchone()
    assert row == (True, "La cita no sustenta la afirmación")
    assert _events(db) == [("discard", "La cita no sustenta la afirmación")]


@pytest.mark.parametrize("reason", [None, "", "   "])
def test_discard_requires_a_reason(db, reason):
    with psycopg.connect(db) as conn:
        add_evidence(conn)
    with psycopg.connect(db) as conn:
        with pytest.raises(psycopg.errors.RaiseException, match="motivo"):
            conn.execute("SELECT discard_evidence('EVID-001', %s)", (reason,))
    assert _scalar(db, "SELECT discarded_at FROM evidences") is None


def test_discarding_twice_or_a_missing_evidence_is_an_error(db):
    with psycopg.connect(db) as conn:
        add_evidence(conn)
        conn.execute("SELECT discard_evidence('EVID-001', 'motivo')")
    with psycopg.connect(db) as conn:
        with pytest.raises(psycopg.errors.RaiseException, match="ya está descartada"):
            conn.execute("SELECT discard_evidence('EVID-001', 'otra vez')")
    with psycopg.connect(db) as conn:
        with pytest.raises(psycopg.errors.RaiseException, match="No existe la evidencia EVID-777"):
            conn.execute("SELECT discard_evidence('EVID-777', 'motivo')")


def test_discard_state_cannot_be_changed_by_hand(db):
    with psycopg.connect(db) as conn:
        add_evidence(conn)
    with psycopg.connect(db) as conn:
        with pytest.raises(psycopg.errors.RaiseException, match="discard_evidence"):
            conn.execute("UPDATE evidences SET discarded_at = now(), discard_reason = 'a mano'")
    with psycopg.connect(db) as conn:
        with pytest.raises(psycopg.errors.RaiseException, match="discard_evidence"):
            add_evidence(conn, discarded_at="2026-01-01", discard_reason="nace descartada")


def test_restore_clears_the_mark_and_keeps_the_history(db):
    with psycopg.connect(db) as conn:
        add_evidence(conn)
        conn.execute("SELECT discard_evidence('EVID-001', 'parecía duplicada')")
    with psycopg.connect(db) as conn:
        conn.execute("SELECT restore_evidence('EVID-001', 'no era duplicada')")
    with psycopg.connect(db) as conn:
        conn.execute("SELECT discard_evidence('EVID-001', 'ahora sí, refutada por el original')")
        conn.execute("SELECT restore_evidence('EVID-001')")
        row = conn.execute("SELECT discarded_at, discard_reason FROM evidences").fetchone()
    assert row == (None, None)
    assert _events(db) == [
        ("discard", "parecía duplicada"),
        ("restore", "no era duplicada"),
        ("discard", "ahora sí, refutada por el original"),
        ("restore", None),
    ]


def test_restoring_an_active_evidence_is_an_error(db):
    with psycopg.connect(db) as conn:
        add_evidence(conn)
    with psycopg.connect(db) as conn:
        with pytest.raises(psycopg.errors.RaiseException, match="no está descartada"):
            conn.execute("SELECT restore_evidence('EVID-001')")


def test_events_cannot_be_edited_or_deleted(db):
    with psycopg.connect(db) as conn:
        add_evidence(conn)
        conn.execute("SELECT discard_evidence('EVID-001', 'motivo')")
    for sql in ("UPDATE evidence_events SET reason = 'otro'", "DELETE FROM evidence_events"):
        with psycopg.connect(db) as conn:
            with pytest.raises(psycopg.errors.RaiseException, match="historial"):
                conn.execute(sql)


def test_discarded_evidences_are_hidden_by_default_but_can_be_filtered(db):
    with psycopg.connect(db) as conn:
        add_evidence(conn)
        add_evidence(conn)
        conn.execute("SELECT discard_evidence('EVID-002', 'motivo')")
        active = [r[0] for r in conn.execute("SELECT evid_id FROM evidences_active ORDER BY evid_id")]
        everything = [r[0] for r in conn.execute("SELECT evid_id FROM evidences ORDER BY evid_id")]
        discarded = [
            r[0] for r in conn.execute("SELECT evid_id FROM evidences WHERE discarded_at IS NOT NULL")
        ]
    assert active == ["EVID-001"]
    assert everything == ["EVID-001", "EVID-002"]
    assert discarded == ["EVID-002"]


# --- Avisos de exportación -------------------------------------------------------------------


def test_discarded_after_export_produces_a_warning(db):
    with psycopg.connect(db) as conn:
        for _ in range(3):
            add_evidence(conn)
        conn.execute("UPDATE evidences SET exported_at = now() WHERE evid_id IN ('EVID-001', 'EVID-002')")
        conn.execute("SELECT discard_evidence('EVID-001', 'motivo')")  # exportada y descartada
        conn.execute("SELECT discard_evidence('EVID-003', 'motivo')")  # descartada sin exportar
        warnings = conn.execute(
            "SELECT evid_id, message FROM evidences_export_warnings ORDER BY evid_id"
        ).fetchall()
    assert warnings == [("EVID-001", "EVID-001 fue descartada: actualiza esa fila en tu matriz")]


def test_restored_evidence_no_longer_warns(db):
    with psycopg.connect(db) as conn:
        add_evidence(conn)
        conn.execute("UPDATE evidences SET exported_at = now()")
        conn.execute("SELECT discard_evidence('EVID-001', 'motivo')")
        conn.execute("SELECT restore_evidence('EVID-001')")
        assert conn.execute("SELECT count(*) FROM evidences_export_warnings").fetchone()[0] == 0


# --- Hipótesis -------------------------------------------------------------------------------


def test_hypotheses_are_seeded_without_client_texts(db):
    with psycopg.connect(db) as conn:
        rows = conn.execute("SELECT code, label FROM hypotheses ORDER BY code").fetchall()
    assert rows == [
        ("HP-01", None), ("HP-02", None), ("HP-03", None), ("HP-04", None), ("HP-05", None),
        ("HP-G", None),
    ]  # fmt: skip
