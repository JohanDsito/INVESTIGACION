"""Fixtures compartidos. Los PDF de prueba viven en <repo>/fixtures/ y no se versionan."""

from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURES_DIR = REPO_ROOT / "fixtures"

RESPUESTAS_PDF = FIXTURES_DIR / "1. C. Bourdieu_respuestas_por_una_antropologia.pdf"
OFICIO_PDF = FIXTURES_DIR / "El_oficio_de_sociologo_Bourdieu_Passeron.pdf"
# Paso 4, tarea 7: documentos sobre el tema de la tesis (ninguno es un escaneo real).
MEN_PDF = FIXTURES_DIR / "articles-404915_recurso_1.pdf"  # informe de gestión, sin números de página
RESTREPO_PDF = FIXTURES_DIR / "INVESTIGACION_EN_EDUCACION.pdf"  # comillas con códigos de Windows-1252
REVISTA_PDF = FIXTURES_DIR / "Revista_Educacion_y_Cultura_No.146.pdf"  # revista a varias columnas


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


@pytest.fixture(scope="session")
def men_pdf() -> Path:
    return _require(MEN_PDF)


@pytest.fixture(scope="session")
def restrepo_pdf() -> Path:
    return _require(RESTREPO_PDF)


@pytest.fixture(scope="session")
def revista_pdf() -> Path:
    return _require(REVISTA_PDF)


# Páginas de Respuestas que se convierten en imagen para simular un escaneo.
IMAGE_ONLY_SOURCE_PAGES = (40, 41, 100)


@pytest.fixture(scope="session")
def image_only_source_pages() -> tuple[int, ...]:
    return IMAGE_ONLY_SOURCE_PAGES


@pytest.fixture(scope="session")
def image_only_pdf(respuestas_pdf, tmp_path_factory) -> Path:
    """PDF sin capa de texto: cada página es solo una imagen (300 ppp) de una página de Respuestas."""
    import pypdfium2 as pdfium

    out = tmp_path_factory.mktemp("escaneo") / "solo_imagen.pdf"
    src = pdfium.PdfDocument(str(respuestas_pdf))
    new = pdfium.PdfDocument.new()
    try:
        for n in IMAGE_ONLY_SOURCE_PAGES:
            page = src[n - 1]
            width, height = page.get_size()
            bitmap = page.render(scale=300 / 72)
            new_page = new.new_page(width, height)
            image = pdfium.PdfImage.new(new)
            image.set_bitmap(bitmap)
            image.set_matrix(pdfium.PdfMatrix().scale(width, height))
            new_page.insert_obj(image)
            new_page.gen_content()
        new.save(str(out))
    finally:
        new.close()
        src.close()
    return out
