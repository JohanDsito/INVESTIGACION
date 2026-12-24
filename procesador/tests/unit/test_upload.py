"""Subida al servidor (``processor subir``), sin red: configuración, comprobaciones previas y recorte."""

import hashlib
import json

import pytest

from processor.upload import (
    UploadError,
    check_api_url,
    read_env_file,
    settings,
    trim_document,
    upload,
)

TOKEN = "token-secreto-de-prueba-0123456789"


def test_api_url_must_be_https_except_on_this_computer():
    assert check_api_url("https://api.example.org/") == "https://api.example.org"
    assert check_api_url("http://127.0.0.1:8000") == "http://127.0.0.1:8000"
    assert check_api_url("http://localhost:8000/") == "http://localhost:8000"
    for bad in ("http://api.example.org", "api.example.org", "ftp://api.example.org", "https://"):
        with pytest.raises(UploadError, match="https://"):
            check_api_url(bad)


def test_settings_from_argument_environment_or_env_file(tmp_path):
    env = tmp_path / ".env"
    env.write_text(f'# comentario\nPROCESSOR_API_URL="https://archivo.example.org"\nexport PROCESSOR_TOKEN={TOKEN}\n',
                   encoding="utf-8")  # fmt: skip
    assert read_env_file(env) == {"PROCESSOR_API_URL": "https://archivo.example.org", "PROCESSOR_TOKEN": TOKEN}
    assert settings({}, env, None) == ("https://archivo.example.org", TOKEN)
    assert settings({"PROCESSOR_API_URL": "https://entorno.example.org"}, env, None)[0] == "https://entorno.example.org"
    assert settings({}, env, "https://argumento.example.org")[0] == "https://argumento.example.org"
    assert settings({"PROCESSOR_API_URL": "https://x.example.org"}, tmp_path / "no.env", None) == ("https://x.example.org", None)
    with pytest.raises(UploadError, match="Falta la dirección de la API"):
        settings({}, tmp_path / "no.env", None)


def test_trim_drops_lines_and_ocr_boxes_without_touching_the_original():
    data = {"document": {}, "pages": [{"pdf_page": 1, "lines": [{"text": "x"}], "ocr": {"words": []},
                                       "clean": {"text": "x"}}], "chunks": []}  # fmt: skip
    trimmed = trim_document(data)
    assert trimmed["pages"] == [{"pdf_page": 1, "clean": {"text": "x"}}]
    assert "lines" in data["pages"][0] and "ocr" in data["pages"][0]


@pytest.fixture
def files(tmp_path):
    pdf = tmp_path / "libro.pdf"
    pdf.write_bytes(b"%PDF-1.4 contenido")
    doc = tmp_path / "libro.json"
    doc.write_text(json.dumps({"document": {"sha256": "0" * 64, "source_file": "libro.pdf"}, "pages": []}),
                   encoding="utf-8")  # fmt: skip
    return doc, pdf


def test_a_pdf_that_is_not_the_one_processed_stops_before_connecting(files):
    doc, pdf = files
    # La dirección no existe: si intentara conectar, el error sería otro.
    with pytest.raises(UploadError, match="El PDF no corresponde a este JSON") as exc:
        upload(doc, pdf, api_url="https://no-existe.invalid", token=TOKEN)
    assert TOKEN not in str(exc.value)


def test_missing_or_invalid_files(files, tmp_path):
    doc, pdf = files
    with pytest.raises(UploadError, match="No existe el archivo"):
        upload(tmp_path / "otro.json", pdf, api_url="https://x.invalid", token=TOKEN)
    bad = tmp_path / "malo.json"
    bad.write_text("no es json", encoding="utf-8")
    with pytest.raises(UploadError, match="no es un JSON del procesador"):
        upload(bad, pdf, api_url="https://x.invalid", token=TOKEN)
    with pytest.raises(UploadError, match="https://"):
        upload(doc, pdf, api_url="http://api.example.org", token=TOKEN)


def test_unreachable_api_gives_a_message_without_secrets(files):
    doc, pdf = files
    data = json.loads(doc.read_text(encoding="utf-8"))
    data["document"]["sha256"] = hashlib.sha256(pdf.read_bytes()).hexdigest()
    doc.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(UploadError, match="No se pudo conectar con la API") as exc:
        upload(doc, pdf, api_url="http://127.0.0.1:9", token=TOKEN)  # puerto cerrado
    assert TOKEN not in str(exc.value)
