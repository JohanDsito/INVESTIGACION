"""Vocabulario inicial del glosario español–inglés (CLAUDE.md §19, tarea 1): lectura del archivo."""

from pathlib import Path

import pytest

from api.glossary import GlossaryError, SEED_FILE, norm_term, read_seed

REPO = Path(__file__).resolve().parents[3]


def write(tmp_path, text):
    path = tmp_path / "glosario.tsv"
    path.write_text(text, encoding="utf-8")
    return path


def test_comments_blank_lines_and_the_header_are_skipped(tmp_path):
    path = write(tmp_path, "# comentario\n\nespañol\tinglés\tnota\ncalidad educativa\teducational quality\t\n"
                           "deserción escolar\tschool dropout\tuna nota\n")  # fmt: skip
    entries = read_seed(path)
    assert [(e.term_es, e.term_en, e.note) for e in entries] == [
        ("calidad educativa", "educational quality", None),
        ("deserción escolar", "school dropout", "una nota"),
    ]


def test_the_note_column_is_optional_and_spaces_are_tidied(tmp_path):
    [entry] = read_seed(write(tmp_path, "  evaluación   docente \t teacher  evaluation\n"))
    assert (entry.term_es, entry.term_en, entry.note) == ("evaluación docente", "teacher evaluation", None)


@pytest.mark.parametrize(
    "line, problem",
    [
        ("solo una columna", "Línea 1"),
        ("a\tb\tc\td", "Línea 1"),
        ("\tschool", "vacío"),
        ("escuela\t  ", "vacío"),
        ("x" * 201 + "\ty", "200"),
    ],
)
def test_bad_lines_are_errors_in_spanish_with_the_line_number(tmp_path, line, problem):
    with pytest.raises(GlossaryError, match=problem):
        read_seed(write(tmp_path, line + "\n"))


def test_a_repeated_pair_is_an_error_ignoring_accents_and_case(tmp_path):
    path = write(tmp_path, "educación\teducation\nEducacion\tEducation\n")
    with pytest.raises(GlossaryError, match="Línea 2.*línea 1"):
        read_seed(path)


def test_a_missing_or_non_utf8_file_is_an_error(tmp_path):
    with pytest.raises(GlossaryError, match="No se encontró"):
        read_seed(tmp_path / "no-existe.tsv")
    path = tmp_path / "latin1.tsv"
    path.write_bytes("educación\teducation\n".encode("latin-1"))
    with pytest.raises(GlossaryError, match="UTF-8"):
        read_seed(path)


def test_norm_term_matches_the_database_rule():
    """Igual que f_norm_term de la base: sin tildes, minúsculas y espacios simples."""
    assert norm_term("  Educación   Básica ") == "educacion basica"
    assert norm_term("Año") == "ano"


def test_the_seed_in_the_repository_is_valid():
    entries = read_seed(REPO / SEED_FILE)
    assert len(entries) >= 60
    pairs = {(norm_term(e.term_es), norm_term(e.term_en)) for e in entries}
    assert ("calidad de la educacion", "education quality") in pairs
    assert ("pruebas saber", "saber tests") in pairs
    # el primer término en inglés de «calidad de la educación» es el que usa la búsqueda
    first = next(e for e in entries if norm_term(e.term_es) == "calidad de la educacion")
    assert first.term_en == "education quality"
