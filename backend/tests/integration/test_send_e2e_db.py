"""Procesar y subir desde el PC del cliente, de extremo a extremo (CLAUDE.md §20, tarea 3).

La API real (uvicorn, en un hilo) contra el clúster de prueba y el almacén en memoria servido por
HTTP, como en ``test_upload_e2e_db.py``, con el token del programa del PC (tipo ``desktop``) y su
versión. El PDF se hace a mano en la prueba (texto inventado, sin derechos de autor) y se procesa
de verdad con el procesador.
"""

import gzip
import hashlib
import http.server
import json
import socket
import threading
import time

import psycopg
import pytest
import uvicorn

from api.auth import create_user, login
from api.db.config import connection_params
from api.storage import LinkError, MemoryStore, json_key, pdf_key
from api.web.app import create_app
from api.web.settings import Settings
from processor import __version__
from processor import cli as processor_cli
from processor.send import SendCancelled, SendError, send, work_dir_for
from processor.upload import UploadError, upload

pytestmark = pytest.mark.postgres

PW = "clave de prueba larga"
TITLE = "Informe inventado sobre la calidad"


# --- PDF de prueba (texto inventado) -------------------------------------------------------------


def _text_pdf(n_pages: int) -> bytes:
    words = "la calidad de la escuela depende de los maestros y de los recursos que llegan a cada aula".split()
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               f"<< /Type /Pages /Kids [{' '.join(f'{4 + 2 * i} 0 R' for i in range(n_pages))}] /Count {n_pages} >>".encode(),
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]  # fmt: skip
    for i in range(n_pages):
        lines = [f"Pagina {i + 1} linea {k + 1}: " + " ".join(words[(i * 5 + k * 3 + j) % len(words)] for j in range(11)) + "."
                 for k in range(14)]  # fmt: skip
        stream = ("BT /F1 11 Tf 14 TL 60 740 Td\n" + "\n".join(f"({t}) Tj T*" for t in lines)
                  + f"\nET\nBT /F1 10 Tf 300 40 Td ({i + 1}) Tj ET").encode("latin-1")  # fmt: skip
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> "
                       f"/Contents {5 + 2 * i} 0 R >>".encode())  # fmt: skip
        objects.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for number, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


# --- Almacén en memoria servido por HTTP ----------------------------------------------------------


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class _StoreHandler(http.server.BaseHTTPRequestHandler):
    store: MemoryStore
    fail_json_puts: list  # cuántas subidas del JSON fallan todavía (una lista para poder cambiarla)

    def log_message(self, *args):
        pass

    def do_PUT(self):
        data = self.rfile.read(int(self.headers["Content-Length"]))
        if self.path.split("?")[0].endswith(".json.gz") and self.fail_json_puts[0] > 0:
            self.fail_json_puts[0] -= 1
            self.send_response(500)
            self.end_headers()
            return
        try:
            self.store.accept_put(f"http://127.0.0.1:{self.server.server_port}{self.path}", data,
                                  self.headers.get("Content-Type"))  # fmt: skip
        except LinkError:
            self.send_response(403)
            self.end_headers()
            return
        self.send_response(200)
        self.end_headers()


@pytest.fixture
def stack(migrated_db, tmp_path):
    store_port = _free_port()
    store = MemoryStore(f"http://127.0.0.1:{store_port}")
    fail = [0]
    handler = type("Handler", (_StoreHandler,), {"store": store, "fail_json_puts": fail})
    store_server = http.server.ThreadingHTTPServer(("127.0.0.1", store_port), handler)
    threading.Thread(target=store_server.serve_forever, daemon=True).start()

    api_port = _free_port()
    settings = Settings(database=connection_params(migrated_db), desktop_min_version=__version__,
                        desktop_guide_url="https://guia.example.org/programa")  # fmt: skip
    app = create_app(settings, store=store)
    api_server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=api_port, log_level="warning",
                                               access_log=False))  # fmt: skip
    thread = threading.Thread(target=api_server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 20
    while not api_server.started:
        assert time.monotonic() < deadline, "la API no arrancó"
        time.sleep(0.05)

    with psycopg.connect(migrated_db) as conn:
        create_user(conn, "luis", PW)
        desktop = login(conn, "luis", PW, kind="desktop", label="Portátil de prueba").token

    pdf = tmp_path / "Informe de la secretaría.pdf"
    pdf.write_bytes(_text_pdf(5))
    try:
        yield {"url": migrated_db, "api": f"http://127.0.0.1:{api_port}", "store": store, "fail": fail,
               "token": desktop, "pdf": pdf, "sha": hashlib.sha256(pdf.read_bytes()).hexdigest(),
               "base": tmp_path / "datos"}  # fmt: skip
    finally:
        api_server.should_exit = True
        thread.join(timeout=10)
        store_server.shutdown()
        store_server.server_close()


def _rows(stack, sql, params=None):
    with psycopg.connect(stack["url"]) as conn:
        return conn.execute(sql, params).fetchall()


def _send(stack, **kw):
    events = []
    kw.setdefault("metadata", {"title": TITLE, "authors": "Autora Inventada", "year_period": "2024"})
    result = send(stack["pdf"], api_url=stack["api"], token=stack["token"], base_dir=stack["base"],
                  on_event=events.append, **kw)  # fmt: skip
    return result, events


def _log(stack) -> str:
    return (stack["base"] / "registro" / "envios.log").read_text(encoding="utf-8")


# --- Pruebas ---------------------------------------------------------------------------------------


def test_a_new_pdf_is_processed_uploaded_and_its_work_folder_removed(stack):
    result, events = _send(stack)
    assert (result.status, result.doc_id, result.pages) == ("loaded", "DOC-064", 5)
    assert result.process is not None and result.process.page_count == 5

    # Avance: las etapas en orden, con páginas y bytes.
    stages = [e.stage for e in events]
    for stage in ("hash", "check", "process", "upload_pdf", "upload_json", "load", "done"):
        assert stage in stages, stage
    assert stages.index("check") < stages.index("process") < stages.index("upload_pdf") < stages.index("load")
    pages = [(e.done, e.total) for e in events if e.stage == "process"]
    assert pages[-1] == (5, 5)
    sent = [e for e in events if e.stage == "upload_pdf" and e.done is not None]
    assert sent[-1].done == sent[-1].total == stack["pdf"].stat().st_size

    # Ficha, archivos y registro de acciones en el servidor.
    assert _rows(stack, "SELECT doc_id, title, authors, year_period, institution FROM documents") == [
        ("DOC-064", TITLE, "Autora Inventada", "2024", None)
    ]
    sha = stack["sha"]
    assert stack["store"].objects[pdf_key(sha)].data == stack["pdf"].read_bytes()
    full = json.loads(gzip.decompress(stack["store"].objects[json_key(sha)].data))
    assert full["document"]["sha256"] == sha and len(full["pages"]) == 5
    assert _rows(stack, "SELECT username, detail->>'via' FROM admin.audit_log WHERE action = 'document_uploaded'") == [
        ("luis", "desktop")
    ]

    # Al terminar bien se borra la carpeta de trabajo (JSON y páginas).
    assert not work_dir_for(stack["base"], sha).exists()

    # Registro local: qué pasó, sin la ficha, el texto, el token ni los enlaces firmados.
    log = _log(stack)
    for event in ("| inicio |", "| procesado |", "| subido |", "| carpeta_borrada |"):
        assert event in log, event
    assert 'doc_id=DOC-064' in log and f"| {__version__} |" in log
    assert TITLE not in log and "Autora Inventada" not in log
    assert stack["token"] not in log and "Signature" not in log and "linea 1" not in log


def test_an_already_uploaded_pdf_is_reported_before_processing(stack):
    first, _ = _send(stack)
    leftover = work_dir_for(stack["base"], stack["sha"])
    leftover.mkdir(parents=True)  # p. ej., de un intento anterior interrumpido
    (leftover / "algo.json").write_text("{}", encoding="utf-8")

    again, events = _send(stack)
    assert (again.status, again.doc_id) == ("already_loaded", first.doc_id)
    assert "ya está en tu biblioteca como DOC-064" in again.message
    assert again.process is None
    assert not [e for e in events if e.stage in ("process", "upload_pdf", "load")]
    assert not leftover.exists()
    assert _rows(stack, "SELECT count(*) FROM documents") == [(1,)]
    assert "| ya_subido |" in _log(stack)


def test_a_failed_upload_keeps_the_work_folder_and_the_retry_resumes_with_the_same_doc_id(stack):
    stack["fail"][0] = 1  # el almacenamiento rechaza la primera subida del JSON
    with pytest.raises(SendError, match="Vuelve a intentarlo"):
        _send(stack)
    work = work_dir_for(stack["base"], stack["sha"])
    assert work.exists()
    assert _rows(stack, "SELECT count(*) FROM documents") == [(0,)]
    assert _rows(stack, "SELECT last_value FROM id_counters WHERE kind = 'DOC'") == [(63,)]  # no se gastó ningún DOC_ID

    result, events = _send(stack)
    assert (result.status, result.doc_id) == ("loaded", "DOC-064")
    assert (result.process.pages_reused, result.process.pages_processed) == (5, 0)  # reanudó
    assert all(e.reused for e in events if e.stage == "process" and e.reused is not None)
    assert not work.exists()
    assert "| error |" in _log(stack)


def test_a_lost_answer_after_loading_gives_the_same_doc_id_on_retry(stack):
    """Si la carga terminó pero la respuesta no llegó, el reintento no gasta otro DOC_ID."""
    first, _ = _send(stack)
    assert first.doc_id == "DOC-064"
    with psycopg.connect(stack["url"]) as conn:  # el contador ya va en 64
        assert conn.execute("SELECT last_value FROM id_counters WHERE kind = 'DOC'").fetchone() == (64,)
    again, _ = _send(stack)
    assert again.doc_id == "DOC-064"
    assert _rows(stack, "SELECT last_value FROM id_counters WHERE kind = 'DOC'") == [(64,)]


def test_cancel_between_pages_keeps_the_folder_and_uploads_nothing(stack):
    seen = []

    def stop():
        return sum(1 for e in seen if e.stage == "process") >= 2

    with pytest.raises(SendCancelled):
        send(stack["pdf"], api_url=stack["api"], token=stack["token"], base_dir=stack["base"],
             on_event=seen.append, should_stop=stop)  # fmt: skip
    assert work_dir_for(stack["base"], stack["sha"]).exists()
    assert _rows(stack, "SELECT count(*) FROM documents") == [(0,)]
    assert not stack["store"].objects
    assert "| cancelado |" in _log(stack)

    result, _ = _send(stack)
    assert result.doc_id == "DOC-064" and result.process.pages_reused == 2


def test_an_old_program_version_is_rejected_before_processing(stack):
    with pytest.raises(SendError, match="Hay una versión nueva del programa") as info:
        _send(stack, app_version="0.4.9")
    assert "https://guia.example.org/programa" in str(info.value)
    assert not work_dir_for(stack["base"], stack["sha"]).exists()  # no llegó a procesar
    assert _rows(stack, "SELECT count(*) FROM documents") == [(0,)]


def test_an_expired_or_closed_session_asks_to_sign_in_again(stack):
    with psycopg.connect(stack["url"]) as conn:
        conn.execute("UPDATE admin.sessions SET revoked_at = now() WHERE kind = 'desktop'")
    with pytest.raises(SendError, match="vuelve a entrar"):
        _send(stack)


def test_the_desktop_token_cannot_replace(stack, tmp_path):
    result, _ = _send(stack)
    out = tmp_path / "otra"
    from processor.pipeline import process_pdf

    processed = process_pdf(stack["pdf"], out)
    with pytest.raises(UploadError, match="no puede reemplazar|reemplaz"):
        upload(processed.output_path, stack["pdf"], api_url=stack["api"], token=stack["token"], replace=True,
               app_version=__version__)  # fmt: skip
    assert _rows(stack, "SELECT count(*) FROM documents") == [(1,)] and result.doc_id == "DOC-064"


def test_the_command_sends_with_the_token_from_the_environment(stack, monkeypatch, capsys):
    monkeypatch.setenv("PROCESSOR_TOKEN", stack["token"])
    monkeypatch.setenv("LOCALAPPDATA", str(stack["base"].parent / "appdata"))
    monkeypatch.chdir(stack["pdf"].parent)
    code = processor_cli.main(["enviar", str(stack["pdf"]), "--api", stack["api"], "--titulo", TITLE,
                               "--anio", "2024"])  # fmt: skip
    out, err = capsys.readouterr()
    assert code == 0, err
    assert "Subido: DOC-064" in out and "5 p" in out
    assert stack["token"] not in out + err
    assert _rows(stack, "SELECT title, year_period FROM documents") == [(TITLE, "2024")]
    assert (stack["base"].parent / "appdata" / "processor" / "registro" / "envios.log").exists()

    code = processor_cli.main(["enviar", str(stack["pdf"]), "--api", stack["api"]])
    out, _ = capsys.readouterr()
    assert code == 0 and "DOC-064" in out
