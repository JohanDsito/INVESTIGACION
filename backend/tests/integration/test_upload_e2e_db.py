"""Subida de extremo a extremo (Paso API, tareas 5 y 6; criterios 5 y 6 de CLAUDE.md §15).

La API real (uvicorn, en un hilo) contra el clúster de prueba, y el almacén en memoria servido
por HTTP en otro hilo, de modo que el procesador hace las mismas peticiones que hará con el
proveedor real: pide permiso a la API, sube los dos archivos con los enlaces firmados y completa.
Sin proveedor real todavía (opción c): falta solo la prueba manual contra él.
"""

import gzip
import hashlib
import http.server
import json
import socket
import threading
import time
import urllib.request

import psycopg
import pytest
import uvicorn

from api.auth import create_processor_token, create_user, login, revoke_user_tokens
from api.db.config import connection_params
from api.storage import LinkError, MemoryStore, json_key, pdf_key
from api.web.app import create_app
from api.web.settings import Settings
from processor import cli as processor_cli
from processor.upload import upload

pytestmark = pytest.mark.postgres

PW = "clave de prueba larga"
PDF = b"%PDF-1.4\n% documento de prueba hecho para esta prueba, sin derechos de autor\n"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class _StoreHandler(http.server.BaseHTTPRequestHandler):
    store: MemoryStore

    def log_message(self, *args):  # sin ruido en la salida de pytest
        pass

    def _url(self) -> str:
        return f"http://127.0.0.1:{self.server.server_port}{self.path}"

    def do_PUT(self):
        data = self.rfile.read(int(self.headers["Content-Length"]))
        try:
            self.store.accept_put(self._url(), data, self.headers.get("Content-Type"))
        except LinkError:
            self.send_response(403)
            self.end_headers()
            return
        self.send_response(200)
        self.end_headers()

    def do_GET(self):
        try:
            data, headers = self.store.read(self._url())
        except LinkError:
            self.send_response(403)
            self.end_headers()
            return
        self.send_response(200)
        for name, value in headers.items():
            self.send_header(name, value.encode("latin-1", "replace").decode("latin-1"))
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


@pytest.fixture
def stack(migrated_db, make_document, tmp_path):
    store_port = _free_port()
    store = MemoryStore(f"http://127.0.0.1:{store_port}")
    handler = type("Handler", (_StoreHandler,), {"store": store})
    store_server = http.server.ThreadingHTTPServer(("127.0.0.1", store_port), handler)
    threading.Thread(target=store_server.serve_forever, daemon=True).start()

    api_port = _free_port()
    app = create_app(Settings(database=connection_params(migrated_db)), store=store)
    api_server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=api_port, log_level="warning",
                                               access_log=False))  # fmt: skip
    thread = threading.Thread(target=api_server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 20
    while not api_server.started:
        assert time.monotonic() < deadline, "la API no arrancó"
        time.sleep(0.05)

    with psycopg.connect(migrated_db) as conn:
        create_user(conn, "investigador", PW)
        web = login(conn, "investigador", PW).token
        _, proc = create_processor_token(conn, "investigador", "PC del investigador")

    pdf = tmp_path / "Educación rural.pdf"
    pdf.write_bytes(PDF)
    data = make_document(sha256=hashlib.sha256(PDF).hexdigest(), doc_id=None, n_pages=3)
    data["document"]["source_file"] = pdf.name
    doc = tmp_path / "Educación rural.json"
    doc.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    try:
        yield {"url": migrated_db, "api": f"http://127.0.0.1:{api_port}", "store": store, "web": web,
               "proc": proc, "pdf": pdf, "json": doc, "sha": data["document"]["sha256"]}  # fmt: skip
    finally:
        api_server.should_exit = True
        thread.join(timeout=10)
        store_server.shutdown()
        store_server.server_close()


def _rows(stack, sql):
    with psycopg.connect(stack["url"]) as conn:
        return conn.execute(sql).fetchall()


def test_processor_uploads_and_the_pdf_can_be_downloaded(stack):
    steps = []
    result = upload(stack["json"], stack["pdf"], api_url=stack["api"], token=stack["proc"], on_step=steps.append)
    assert (result.status, result.doc_id, result.pages, result.chunks) == ("loaded", "DOC-064", 3, 4)
    assert any("Subiendo el PDF" in s for s in steps) and any("Cargando" in s for s in steps)

    # Archivos en el almacenamiento, nombrados por sha256; el JSON completo, comprimido y entero.
    store, sha = stack["store"], stack["sha"]
    assert store.objects[pdf_key(sha)].data == PDF
    assert gzip.decompress(store.objects[json_key(sha)].data) == stack["json"].read_bytes()
    assert _rows(stack, "SELECT doc_id, r2_pdf_key, r2_json_key FROM documents") == [("DOC-064", pdf_key(sha), json_key(sha))]
    assert _rows(stack, "SELECT count(*) FROM pages") == [(3,)]
    assert _rows(stack, "SELECT username, action, detail->>'via' FROM admin.audit_log WHERE action = 'document_uploaded'") == [
        ("investigador", "document_uploaded", "processor")
    ]

    # El PDF solo se descarga con sesión, por un enlace que vence en 5 minutos (criterio 6).
    request = urllib.request.Request(f"{stack['api']}/documents/DOC-064/pdf",
                                     headers={"Authorization": f"Bearer {stack['web']}"})  # fmt: skip
    with urllib.request.urlopen(request) as response:
        link = json.loads(response.read())
    assert link["expires_in"] == 300
    with urllib.request.urlopen(link["url"]) as response:
        assert response.read() == PDF
        assert response.headers["Content-Disposition"].startswith("inline;")


def test_repeating_the_upload_does_not_duplicate_and_replace_keeps_the_doc_id(stack):
    first = upload(stack["json"], stack["pdf"], api_url=stack["api"], token=stack["proc"], doc_id="DOC-007")
    assert first.doc_id == "DOC-007"
    again = upload(stack["json"], stack["pdf"], api_url=stack["api"], token=stack["proc"])
    assert again.status == "already_loaded" and again.doc_id == "DOC-007" and "--reemplazar" in again.message
    replaced = upload(stack["json"], stack["pdf"], api_url=stack["api"], token=stack["proc"], replace=True)
    assert (replaced.status, replaced.doc_id) == ("replaced", "DOC-007")
    assert _rows(stack, "SELECT count(*) FROM documents") == [(1,)]
    assert _rows(stack, "SELECT action FROM admin.audit_log WHERE action LIKE 'document_%' ORDER BY id") == [
        ("document_uploaded",), ("document_replaced",)
    ]


def test_the_command_reads_the_token_from_the_environment(stack, monkeypatch, capsys):
    monkeypatch.setenv("PROCESSOR_TOKEN", stack["proc"])
    monkeypatch.chdir(stack["json"].parent)
    code = processor_cli.main(["subir", str(stack["json"]), "--pdf", str(stack["pdf"]), "--api", stack["api"]])
    out, err = capsys.readouterr()
    assert code == 0, err
    # La captura de pytest pierde las tildes (main reconfigura la salida a UTF-8): se comparan tramos sin ellas.
    assert "Subido: DOC-064" in out and "3 p" in out and "4 fragmentos." in out
    assert "Aviso: DOC-064 lo asign" in out
    assert stack["proc"] not in out + err and "signature=" not in out + err

    code = processor_cli.main(["subir", str(stack["json"]), "--pdf", str(stack["pdf"]), "--api", stack["api"]])
    out, _ = capsys.readouterr()
    assert code == 0 and "cargado como DOC-064" in out


def test_a_revoked_token_cannot_upload(stack, monkeypatch, capsys):
    with psycopg.connect(stack["url"]) as conn:
        revoke_user_tokens(conn, "investigador")  # revoca también la sesión web
    monkeypatch.setenv("PROCESSOR_TOKEN", stack["proc"])
    monkeypatch.chdir(stack["json"].parent)
    code = processor_cli.main(["subir", str(stack["json"]), "--pdf", str(stack["pdf"]), "--api", stack["api"]])
    _, err = capsys.readouterr()
    assert code == 1 and "fue revocado" in err
    assert _rows(stack, "SELECT count(*) FROM documents") == [(0,)]
