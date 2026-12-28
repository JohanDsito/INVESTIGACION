"""``cargar-glosario``: el vocabulario inicial entra propuesto y nunca pisa lo del investigador (§19, tarea 1)."""

import os
import subprocess
import sys

import psycopg
import pytest

from api.glossary import SeedEntry, load_seed

pytestmark = pytest.mark.postgres

ENTRIES = [SeedEntry("calidad educativa", "educational quality", None),
           SeedEntry("deserción escolar", "school dropout", "nota del archivo"),
           SeedEntry("evaluación docente", "teacher evaluation", None)]  # fmt: skip


def rows(conn):
    return conn.execute(
        "SELECT term_es, term_en, note, status, origin, deleted_at IS NOT NULL FROM glossary_terms ORDER BY id"
    ).fetchall()


def test_the_seed_enters_as_proposed_and_repeating_adds_nothing(migrated_db):
    with psycopg.connect(migrated_db) as conn:
        first = load_seed(conn, ENTRIES)
        second = load_seed(conn, ENTRIES)
        found = rows(conn)
    assert (first.added, first.already) == (3, 0)
    assert (second.added, second.already) == (0, 3)
    assert found[1] == ("deserción escolar", "school dropout", "nota del archivo", "proposed", "seed", False)
    assert {r[3] for r in found} == {"proposed"}


def test_the_seed_never_touches_what_the_researcher_confirmed_edited_or_deleted(migrated_db):
    with psycopg.connect(migrated_db) as conn:
        load_seed(conn, ENTRIES)
        conn.execute("UPDATE glossary_terms SET status = 'confirmed', confirmed_at = now(), note = 'mía' "
                     "WHERE term_es = 'calidad educativa'")  # fmt: skip
        conn.execute("UPDATE glossary_terms SET term_en = 'teacher assessment', edited_at = now() "
                     "WHERE term_es = 'evaluación docente'")  # fmt: skip
        conn.execute("UPDATE glossary_terms SET deleted_at = now() WHERE term_es = 'deserción escolar'")
        before = rows(conn)
        again = load_seed(conn, ENTRIES[:2])
        after = rows(conn)
    assert again.added == 0
    assert after == before
    # aunque el par editado ya no es el del archivo, el del archivo no vuelve a proponerse
    with psycopg.connect(migrated_db) as conn:
        assert load_seed(conn, ENTRIES).added == 0
        assert len(rows(conn)) == 3


def test_a_pair_the_researcher_added_is_not_proposed_again(migrated_db):
    with psycopg.connect(migrated_db) as conn:
        conn.execute("INSERT INTO glossary_terms (term_es, term_en, origin, status, confirmed_at) "
                     "VALUES ('Calidad Educativa', 'Educational Quality', 'user', 'confirmed', now())")  # fmt: skip
        result = load_seed(conn, ENTRIES)
        found = rows(conn)
    assert (result.added, result.already) == (2, 1)
    assert [r[0] for r in found] == ["Calidad Educativa", "deserción escolar", "evaluación docente"]


def test_the_command_loads_the_file_and_reports(migrated_db, tmp_path):
    path = tmp_path / "glosario.tsv"
    path.write_text("español\tinglés\tnota\ncalidad educativa\teducational quality\t\n", encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k != "DATABASE_URL"}
    env.update(PYTHONIOENCODING="utf-8", DATABASE_URL=migrated_db)

    def run():
        return subprocess.run([sys.executable, "-m", "api.db", "cargar-glosario", "--archivo", str(path)],
                              cwd=tmp_path, env=env, capture_output=True, text=True, encoding="utf-8", timeout=120)  # fmt: skip

    first, second = run(), run()
    assert first.returncode == 0, first.stderr
    assert "1 nuevo" in first.stdout and "propuesto" in first.stdout
    assert "0 nuevos" in second.stdout and "1 ya estaba" in second.stdout


def test_the_command_refuses_a_bad_file_before_connecting(tmp_path):
    path = tmp_path / "malo.tsv"
    path.write_text("una sola columna\n", encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k != "DATABASE_URL"}
    env.update(PYTHONIOENCODING="utf-8", DATABASE_URL="postgresql://nadie@127.0.0.1:1/nada")
    result = subprocess.run([sys.executable, "-m", "api.db", "cargar-glosario", "--archivo", str(path)],
                            cwd=tmp_path, env=env, capture_output=True, text=True, encoding="utf-8", timeout=120)  # fmt: skip
    assert result.returncode == 1
    assert "Línea 1" in result.stderr
    assert "Base de datos" not in result.stdout


def test_active_entries_leave_out_deleted_ones_in_id_order(migrated_db):
    from api.glossary import active_entries

    with psycopg.connect(migrated_db) as conn:
        load_seed(conn, ENTRIES)
        conn.execute("UPDATE glossary_terms SET deleted_at = now() WHERE term_es = 'deserción escolar'")
        conn.execute("UPDATE glossary_terms SET status = 'confirmed', confirmed_at = now() "
                     "WHERE term_es = 'evaluación docente'")  # fmt: skip
        found = active_entries(conn)
    assert [(e.term_es, e.term_en, e.status) for e in found] == [
        ("calidad educativa", "educational quality", "proposed"),
        ("evaluación docente", "teacher evaluation", "confirmed"),
    ]
    assert found[0].id < found[1].id


def test_translation_with_the_repository_seed(migrated_db):
    """El vocabulario inicial traduce los temas de la tarea 0 y los nombres propios (todo propuesto)."""
    from api.glossary import SEED_FILE, active_entries, read_seed
    from api.sources.translate import translate

    root = __import__("pathlib").Path(__file__).resolve().parents[3]
    with psycopg.connect(migrated_db) as conn:
        load_seed(conn, read_seed(root / SEED_FILE))
        entries = active_entries(conn)
    expected = {
        "calidad de la educación Colombia": "education quality Colombia",
        "evaluación docente": "teacher evaluation",
        "pruebas Saber": "Saber tests",
        "acreditación de alta calidad": "high quality accreditation",
        # ajuste del 28 dic. 2026: el país al comienzo se mantiene por el glosario
        "Colombia calidad de la educación": "Colombia education quality",
        "Colombia evaluación docente": "Colombia teacher evaluation",
        "OCDE Banco Mundial calidad": "OECD World Bank quality",
        # «Saber» solo en expresiones completas (28 dic. 2026)
        "saber pedagógico": "pedagogical knowledge",
        "Saber 11 Colombia": "Saber 11 Colombia",
        "Saber Pro": "Saber Pro",
    }
    for spanish, english in expected.items():
        t = translate(spanish, entries)
        assert t.query == english, spanish
        assert t.dropped == () and t.kept == ()
        assert t.used and all(u.status == "proposed" for u in t.used)


def test_saber_alone_is_not_the_name_of_the_tests(migrated_db):
    """«saber» suelto no es el nombre de las pruebas: se quita (no está en el glosario)."""
    from api.glossary import SEED_FILE, active_entries, read_seed
    from api.sources.translate import translate

    root = __import__("pathlib").Path(__file__).resolve().parents[3]
    seed = read_seed(root / SEED_FILE)
    assert "saber" not in {e.term_es.lower() for e in seed}
    with psycopg.connect(migrated_db) as conn:
        load_seed(conn, seed)
        entries = active_entries(conn)
    t = translate("el saber del docente", entries)
    assert t.query == "teacher" and t.dropped == ("saber",)
    assert translate("saber pedagógico de los maestros", entries).query == "pedagogical knowledge teachers"
