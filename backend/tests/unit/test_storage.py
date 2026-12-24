"""Almacenamiento de archivos compatible con S3 (Paso API, tarea 5; CLAUDE.md §15).

La firma de :class:`S3Store` no usa la red: se prueba con boto3 y claves inventadas.
"""

from urllib.parse import parse_qs, unquote, urlsplit

import pytest

from api.storage import (
    JSON_TYPE,
    PDF_TYPE,
    LinkError,
    MemoryStore,
    S3Store,
    StorageConfigError,
    StorageSettings,
    content_disposition,
    json_key,
    pdf_key,
    storage_settings,
)

SHA = "ab" * 32
SECRET = "secreto-de-prueba-que-no-debe-salir-0123456789"
FULL = {
    "STORAGE_ENDPOINT": "https://cuenta.r2.cloudflarestorage.com/",
    "STORAGE_BUCKET": "biblioteca",
    "STORAGE_ACCESS_KEY_ID": "AKIDPRUEBA",
    "STORAGE_SECRET_ACCESS_KEY": SECRET,
}


def test_keys_are_named_by_sha256():
    assert pdf_key(SHA) == f"docs/{SHA}/original.pdf"
    assert json_key(SHA) == f"docs/{SHA}/procesado.json.gz"


# --- Configuración ------------------------------------------------------------------------------


def test_no_variables_means_no_storage():
    assert storage_settings({}) is None
    assert storage_settings({"STORAGE_BUCKET": "  "}) is None


def test_all_variables_give_settings_and_the_secret_is_not_in_repr():
    settings = storage_settings(FULL)
    assert settings == StorageSettings("https://cuenta.r2.cloudflarestorage.com", "biblioteca", "AKIDPRUEBA", SECRET)
    assert settings.region == "auto"
    assert SECRET not in repr(settings)
    assert storage_settings({**FULL, "STORAGE_REGION": "us-east-005"}).region == "us-east-005"


def test_some_variables_name_the_missing_ones_without_values():
    with pytest.raises(StorageConfigError) as exc:
        storage_settings({"STORAGE_ENDPOINT": FULL["STORAGE_ENDPOINT"], "STORAGE_SECRET_ACCESS_KEY": SECRET})
    message = str(exc.value)
    assert "STORAGE_BUCKET" in message and "STORAGE_ACCESS_KEY_ID" in message
    assert SECRET not in message


def test_endpoint_must_be_https():
    with pytest.raises(StorageConfigError, match="https://"):
        storage_settings({**FULL, "STORAGE_ENDPOINT": "http://cuenta.example.com"})


def test_content_disposition_opens_inline_with_the_name():
    value = content_disposition("1. C. Bourdieu_respuestas.pdf")
    assert value.startswith('inline; filename="1. C. Bourdieu_respuestas.pdf"')
    accented = content_disposition('Educación "rural"; 1994.pdf')
    assert 'filename="Educacion _rural__ 1994.pdf"' in accented
    assert "filename*=UTF-8''Educaci%C3%B3n%20%22rural%22%3B%201994.pdf" in accented


# --- S3Store: firma sin red ---------------------------------------------------------------------


@pytest.fixture
def s3():
    return S3Store(storage_settings(FULL))


def test_s3_get_link_expires_in_300_seconds_and_hides_the_secret(s3):
    url = s3.presigned_get(pdf_key(SHA), expires_in=300, filename="libro.pdf")
    parts = urlsplit(url)
    query = parse_qs(parts.query)
    assert parts.scheme == "https" and parts.netloc == "cuenta.r2.cloudflarestorage.com"
    assert parts.path == f"/biblioteca/docs/{SHA}/original.pdf"
    assert query["X-Amz-Expires"] == ["300"]
    assert query["X-Amz-Algorithm"] == ["AWS4-HMAC-SHA256"]
    assert query["X-Amz-Credential"][0].startswith("AKIDPRUEBA/")
    assert query["X-Amz-Signature"][0]
    assert query["response-content-type"] == [PDF_TYPE]
    assert query["response-content-disposition"][0].startswith("inline;")
    assert SECRET not in url and SECRET not in unquote(url)


def test_s3_put_link_signs_the_content_type(s3):
    url = s3.presigned_put(json_key(SHA), expires_in=3600, content_type=JSON_TYPE)
    query = parse_qs(urlsplit(url).query)
    assert query["X-Amz-Expires"] == ["3600"]
    assert "content-type" in query["X-Amz-SignedHeaders"][0]
    assert SECRET not in unquote(url)


# --- MemoryStore ------------------------------------------------------------------------------


class Clock:
    def __init__(self):
        self.now = 1_000_000.0

    def __call__(self):
        return self.now


def test_memory_store_put_and_get_with_valid_links():
    clock = Clock()
    store = MemoryStore(clock=clock)
    put = store.presigned_put(pdf_key(SHA), expires_in=60, content_type=PDF_TYPE)
    assert store.accept_put(put, b"%PDF-1.4 prueba", PDF_TYPE) == pdf_key(SHA)
    assert store.size(pdf_key(SHA)) == len(b"%PDF-1.4 prueba")
    assert store.size(json_key(SHA)) is None
    data, headers = store.read(store.presigned_get(pdf_key(SHA), expires_in=300, filename="libro.pdf"))
    assert data == b"%PDF-1.4 prueba"
    assert headers["Content-Type"] == PDF_TYPE and headers["Content-Disposition"].startswith("inline;")


def test_memory_store_rejects_expired_tampered_and_wrong_links():
    clock = Clock()
    store = MemoryStore(clock=clock)
    put = store.presigned_put(pdf_key(SHA), expires_in=60, content_type=PDF_TYPE)
    store.accept_put(put, b"x", PDF_TYPE)
    get = store.presigned_get(pdf_key(SHA), expires_in=300)
    with pytest.raises(LinkError, match="Content-Type"):
        store.accept_put(put, b"x", "text/plain")
    with pytest.raises(LinkError, match="Firma"):
        store.read(get.replace(SHA, "cd" * 32))
    with pytest.raises(LinkError, match="Firma"):
        store.accept_put(get, b"x", PDF_TYPE)  # un enlace de lectura no sirve para escribir
    clock.now += 301
    with pytest.raises(LinkError, match="venció"):
        store.read(get)
