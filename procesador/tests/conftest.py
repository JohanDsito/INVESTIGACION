"""Fixtures compartidos. Los PDF de prueba viven en <repo>/fixtures/ y no se versionan."""

from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURES_DIR = REPO_ROOT / "fixtures"

RESPUESTAS_PDF = FIXTURES_DIR / "1. C. Bourdieu_respuestas_por_una_antropologia.pdf"
OFICIO_PDF = FIXTURES_DIR / "El_oficio_de_sociologo_Bourdieu_Passeron.pdf"


def _require(path: Path) -> Path:
    if not path.exists():
        pytest.skip(f"Falta el archivo de prueba: {path.name}")
    return path


@pytest.fixture(scope="session")
def respuestas_pdf() -> Path:
    return _require(RESPUESTAS_PDF)


@pytest.fixture(scope="session")
def oficio_pdf() -> Path:
    return _require(OFICIO_PDF)
