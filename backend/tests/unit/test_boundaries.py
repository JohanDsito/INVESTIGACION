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


def test_processor_uploads_with_the_standard_library_only():
    """La subida (tarea 6 del Paso API) usa urllib: ni boto3 ni clientes HTTP de terceros, y nunca
    el código del backend. Las claves del almacenamiento no salen de la API."""
    pattern = re.compile(r"^\s*(import|from)\s+(boto3|botocore|requests|httpx|urllib3|api)\b", re.M)
    offenders = [
        str(path.relative_to(PROCESSOR))
        for path in (PROCESSOR / "src").rglob("*.py")
        if pattern.search(path.read_text(encoding="utf-8"))
    ]
    assert offenders == []
    project = tomllib.loads((PROCESSOR / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert not [d for d in project.get("dependencies", []) if re.match(r"\s*(boto3|requests|httpx)", d, re.I)]
