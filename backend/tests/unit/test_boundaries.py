"""El procesador nunca se conecta directo a la base de datos (CLAUDE.md §13)."""

import re
import tomllib
from pathlib import Path

PROCESSOR = Path(__file__).resolve().parents[3] / "procesador"


def test_processor_does_not_declare_database_drivers():
    project = tomllib.loads((PROCESSOR / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    declared = list(project.get("dependencies", []))
    for extra in project.get("optional-dependencies", {}).values():
        declared.extend(extra)
    assert not [d for d in declared if re.match(r"\s*(psycopg|pg8000|asyncpg)", d, re.I)]


def test_processor_does_not_import_database_drivers():
    pattern = re.compile(r"^\s*(import|from)\s+(psycopg|pg8000|asyncpg)\b", re.M)
    offenders = [
        str(path.relative_to(PROCESSOR))
        for path in (PROCESSOR / "src").rglob("*.py")
        if pattern.search(path.read_text(encoding="utf-8"))
    ]
    assert offenders == []
