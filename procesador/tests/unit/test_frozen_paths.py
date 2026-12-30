"""El programa instalado usa su propia Tesseract y sus idiomas, nunca los del PC (CLAUDE.md §20, tarea 5)."""

import sys
import tomllib
from pathlib import Path

import pytest

from processor import __version__, ocr

ROOT = Path(__file__).resolve().parents[2]


def _fake_exe(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    exe = folder / "tesseract.exe"
    exe.write_bytes(b"MZ")
    return exe


@pytest.fixture
def other_tesseract(monkeypatch, tmp_path):
    """Otra Tesseract en el PATH y otro TESSDATA_PREFIX, como en un PC que ya tenía una instalada."""
    exe = _fake_exe(tmp_path / "otra")
    monkeypatch.setenv("PATH", str(exe.parent))
    monkeypatch.setenv("TESSDATA_PREFIX", str(tmp_path / "otra" / "tessdata"))
    return exe


def _frozen(monkeypatch, tmp_path, *, with_tesseract: bool = True) -> Path:
    exe_dir = tmp_path / "Programs" / "Enviar a mi biblioteca"
    (exe_dir / "tesseract" / "tessdata").mkdir(parents=True)
    if with_tesseract:
        _fake_exe(exe_dir / "tesseract")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe_dir / "EnviarAMiBiblioteca.exe"))
    return exe_dir


def test_installed_program_uses_its_own_tesseract_and_languages(monkeypatch, tmp_path, other_tesseract):
    exe_dir = _frozen(monkeypatch, tmp_path)
    assert ocr.find_tesseract() == str(exe_dir / "tesseract" / "tesseract.exe")
    assert ocr.default_tessdata_dir() == exe_dir / "tesseract" / "tessdata"
    assert ocr.tesseract_source() == "incluido"


def test_installed_program_without_its_tesseract_never_falls_back_to_the_pc_one(monkeypatch, tmp_path, other_tesseract):
    _frozen(monkeypatch, tmp_path, with_tesseract=False)
    assert ocr.find_tesseract() is None
    assert ocr.tesseract_source() == "ninguno"
    with pytest.raises(ocr.OcrUnavailableError):
        ocr.check_ocr_available()


def test_from_source_the_pc_tesseract_is_used(monkeypatch, other_tesseract):
    monkeypatch.delattr(sys, "frozen", raising=False)
    assert Path(ocr.find_tesseract()).resolve() == other_tesseract.resolve()
    assert ocr.tesseract_source() == "sistema"
    assert ocr.default_tessdata_dir() == other_tesseract.parent / "tessdata"


def test_package_version_comes_from_the_code():
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert "version" not in data["project"] and "version" in data["project"]["dynamic"]
    assert data["tool"]["setuptools"]["dynamic"]["version"] == {"attr": "processor.__version__"}
    assert __version__ == "0.7.0"
