"""Prueba real del almacenamiento (Paso API, tareas 5 y 6; criterios 5 y 6 de CLAUDE.md §15).

Manual: solo corre con ``pytest --almacenamiento-real`` y las variables ``STORAGE_*`` en el entorno
o en el ``.env``. Usa el bucket de verdad, pero la API en este PC y una base desechable (el clúster
de prueba): el documento de prueba no gasta un DOC_ID de la base real.

El documento es de dominio público (comienzo de *Don Quijote*), hecho aquí con pypdfium2 y pasado
por el procesador. Al terminar se borran del bucket todas las versiones de lo que se subió.

Tarda algo más de 5 minutos: espera a que venza el enlace del PDF (300 s).
"""

from __future__ import annotations

import gzip
import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path

import psycopg
import pytest
import uvicorn

from api.auth import create_processor_token, create_user, login
from api.db.config import connection_params, default_env_file, parse_env_file
from api.storage import JSON_TYPE, PDF_TYPE, S3Store, content_disposition, json_key, pdf_key, storage_settings
from api.web.app import create_app
from api.web.settings import Settings
from processor.upload import file_sha256, upload

sys.path.insert(0, str(Path(__file__).parent))
from dominio_publico import make_pdf  # noqa: E402

pytestmark = [pytest.mark.postgres, pytest.mark.real_storage]

PW = "clave de prueba larga"
FILENAME = "Quijote_capítulo_1.pdf"
LINK_SECONDS = 300


def _report(line: str) -> None:
    print(f"[almacenamiento real] {line}", flush=True)


def _store_settings():
    values = {**parse_env_file(default_env_file(Path.cwd()) or Path("no-existe")), **os.environ}
    settings = storage_settings({k: v for k, v in values.items() if k.startswith("STORAGE_")})
    if settings is None:
        pytest.skip("Faltan las variables STORAGE_* (ver docs/guia_b2.md).")
    return settings


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _status(request: urllib.request.Request | str) -> tuple[int, bytes, dict]:
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.status, response.read(), dict(response.headers)
    except urllib.error.HTTPError as error:
        return error.code, error.read(), dict(error.headers)


def _put(url: str, data: bytes, content_type: str | None) -> int:
    headers = {"Content-Length": str(len(data))}
    if content_type is not None:
        headers["Content-Type"] = content_type
    request = urllib.request.Request(url, data=data, method="PUT", headers=headers)
    return _status(request)[0]


def _delete_prefix(store: S3Store, prefix: str) -> int:
    """Borra todas las versiones (y marcas de borrado) bajo ``prefix``. Devuelve cuántas."""
    client, removed = store._client, 0
    response = client.list_object_versions(Bucket=store.bucket, Prefix=prefix)
    for item in response.get("Versions", []) + response.get("DeleteMarkers", []):
        client.delete_object(Bucket=store.bucket, Key=item["Key"], VersionId=item["VersionId"])
        removed += 1
    return removed


@pytest.fixture
def real(migrated_db, tmp_path):
    settings = _store_settings()
    store = S3Store(settings)

    pdf = make_pdf(tmp_path / FILENAME)
    out = tmp_path / "salida"
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    result = subprocess.run([sys.executable, "-m", "processor", "procesar", str(pdf), "--salida", str(out)],
                            capture_output=True, text=True, encoding="utf-8", env=env, timeout=300)  # fmt: skip
    assert result.returncode == 0, result.stderr[-500:]
    doc_json = out / f"{pdf.stem}.json"
    sha = file_sha256(pdf)
    test_prefix = f"docs/prueba-{uuid.uuid4().hex[:12]}/"

    api_port = _free_port()
    app = create_app(Settings(database=connection_params(migrated_db), storage=settings), store=store)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=api_port, log_level="warning",
                                           access_log=False))  # fmt: skip
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 20
    while not server.started:
        assert time.monotonic() < deadline, "la API no arrancó"
        time.sleep(0.05)

    with psycopg.connect(migrated_db) as conn:
        create_user(conn, "investigador", PW)
        web = login(conn, "investigador", PW).token
        _, proc = create_processor_token(conn, "investigador", "PC de prueba")

    assert store.size(pdf_key(sha)) is None, "el PDF de prueba ya estaba en el bucket"
    try:
        yield {"db": migrated_db, "api": f"http://127.0.0.1:{api_port}", "store": store, "settings": settings,
               "web": web, "proc": proc, "pdf": pdf, "json": doc_json, "sha": sha, "prefix": test_prefix}  # fmt: skip
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        removed = _delete_prefix(store, f"docs/{sha}/") + _delete_prefix(store, test_prefix)
        _report(f"limpieza: {removed} versiones borradas del bucket")
        assert store.size(pdf_key(sha)) is None and store.size(json_key(sha)) is None


def test_real_storage(real):
    store, sha, settings = real["store"], real["sha"], real["settings"]
    pdf_bytes = real["pdf"].read_bytes()

    # 1. Subida con el procesador: los dos archivos van directo al bucket y la base se carga.
    first = upload(real["json"], real["pdf"], api_url=real["api"], token=real["proc"])
    assert (first.status, first.doc_id, first.pages) == ("loaded", "DOC-064", 3)
    assert store.size(pdf_key(sha)) == len(pdf_bytes)
    gz_size = store.size(json_key(sha))
    assert gz_size and gz_size > 0
    _report(f"subida: {first.doc_id}, {first.pages} páginas, {first.chunks} fragmentos; "
            f"PDF {len(pdf_bytes)} B y JSON comprimido {gz_size} B en el bucket")  # fmt: skip

    # 2. Repetir no duplica nada.
    again = upload(real["json"], real["pdf"], api_url=real["api"], token=real["proc"])
    assert (again.status, again.doc_id) == ("already_loaded", "DOC-064")
    with psycopg.connect(real["db"]) as conn:
        assert conn.execute("SELECT count(*) FROM documents").fetchone()[0] == 1
    _report("repetir la subida: «ya cargado», sin duplicar")

    # 3. Enlace al PDF por la API (solo con sesión web): abre el PDF con su nombre.
    request = urllib.request.Request(f"{real['api']}/documents/DOC-064/pdf",
                                     headers={"Authorization": f"Bearer {real['web']}"})  # fmt: skip
    code, body, _ = _status(request)
    assert code == 200
    link = json.loads(body)
    assert link["expires_in"] == LINK_SECONDS and link["filename"] == FILENAME
    query = urllib.parse.parse_qs(urllib.parse.urlsplit(link["url"]).query)
    assert query["X-Amz-Expires"] == [str(LINK_SECONDS)]
    signed_at = datetime.strptime(query["X-Amz-Date"][0], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc).timestamp()
    assert settings.secret_access_key not in link["url"]

    code, data, headers = _status(link["url"])
    assert code == 200 and data == pdf_bytes
    assert headers.get("Content-Type") == PDF_TYPE
    assert headers.get("Content-Disposition") == content_disposition(FILENAME)
    _report(f"descarga con el enlace: 200, Content-Type {headers.get('Content-Type')}, "
            f"Content-Disposition {headers.get('Content-Disposition')}")  # fmt: skip

    # 4. Sin firma o con la firma alterada, B2 no lo entrega (bucket privado).
    bare = f"{settings.endpoint}/{settings.bucket}/{pdf_key(sha)}"
    bare_code = _status(bare)[0]
    signature = query["X-Amz-Signature"][0]
    altered = link["url"].replace(signature, signature[:-1] + ("0" if signature[-1] != "0" else "1"))
    altered_code = _status(altered)[0]
    assert bare_code in (401, 403) and altered_code in (401, 403)
    _report(f"sin firma: {bare_code}; firma alterada: {altered_code}")

    # 5. La subida exige el Content-Type firmado.
    key = real["prefix"] + "prueba.pdf"
    put_url = store.presigned_put(key, expires_in=600, content_type=PDF_TYPE)
    wrong = _put(put_url, b"%PDF-1.4 prueba", "text/plain")
    other = _put(put_url, b"%PDF-1.4 prueba", JSON_TYPE)
    missing = _put(put_url, b"%PDF-1.4 prueba", None)
    assert store.size(key) is None
    right = _put(put_url, b"%PDF-1.4 prueba", PDF_TYPE)
    assert wrong in (400, 403) and other in (400, 403) and missing in (400, 403) and right == 200
    assert store.size(key) == len(b"%PDF-1.4 prueba")
    _report(f"subida con otro Content-Type: text/plain {wrong}, {JSON_TYPE} {other}, sin cabecera {missing}; "
            f"con el firmado: {right}")  # fmt: skip

    # 6. El JSON completo del bucket es el del procesador (sin recortar).
    json_url = store._client.generate_presigned_url("get_object", Params={"Bucket": store.bucket,
                                                    "Key": json_key(sha)}, ExpiresIn=60)  # fmt: skip
    code, data, _ = _status(json_url)
    assert code == 200 and gzip.decompress(data) == real["json"].read_bytes()
    _report("JSON completo en el bucket: idéntico al del procesador")

    # 7. El enlace del PDF vence a los 300 s: vale a los ~290 s y no a los ~305 s.
    time.sleep(max(0.0, signed_at + LINK_SECONDS - 10 - time.time()))
    before = _status(link["url"])[0]
    time.sleep(max(0.0, signed_at + LINK_SECONDS + 5 - time.time()))
    after_code, after_body, _ = _status(link["url"])
    assert before == 200, f"a los ~290 s el enlace ya no valía ({before})"
    assert after_code in (401, 403), f"a los ~305 s el enlace seguía valiendo ({after_code})"
    expired = b"expired" in after_body.lower()
    _report(f"vencimiento: a los ~290 s {before}; a los ~305 s {after_code}"
            f"{' (B2: «Request has expired»)' if expired else ''}")  # fmt: skip
