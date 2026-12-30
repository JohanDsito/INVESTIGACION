"""Capa de red de las fuentes (CLAUDE.md §17): solo biblioteca estándar, errores clasificados.

Usa un servidor local en 127.0.0.1; nada sale a internet.
"""

import http.server
import socket
import threading
import time

import pytest

import json

from api.sources.http import USER_AGENT, FetchError, fetch, post_json


class Handler(http.server.BaseHTTPRequestHandler):
    seen = {}

    def log_message(self, *args):
        pass

    def do_GET(self):
        Handler.seen = dict(self.headers)
        if self.path == "/lento":
            time.sleep(1.5)
        if self.path == "/error":
            self.send_response(429)
            self.end_headers()
            self.wfile.write(b'{"reason": "daily_budget"}')
            return
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"ok": true}')

    def do_POST(self):
        Handler.seen = dict(self.headers)
        Handler.body = self.rfile.read(int(self.headers["Content-Length"]))
        if self.path == "/cupo":
            self.send_response(432)
            self.end_headers()
            self.wfile.write(b'{"detail": {"error": "limit"}}')
            return
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"results": []}')


@pytest.fixture(scope="module")
def server():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def test_a_normal_answer_returns_the_body_and_sends_a_generic_user_agent(server):
    assert fetch(f"{server}/", {"Authorization": "Bearer x"}, 5) == b'{"ok": true}'
    assert Handler.seen["User-Agent"] == USER_AGENT
    assert Handler.seen["Authorization"] == "Bearer x"


def test_an_http_error_keeps_its_status_and_body(server):
    with pytest.raises(FetchError) as exc:
        fetch(f"{server}/error", {}, 5)
    assert (exc.value.kind, exc.value.status) == ("http", 429)
    assert b"daily_budget" in exc.value.body


def test_a_slow_answer_is_a_timeout(server):
    with pytest.raises(FetchError) as exc:
        fetch(f"{server}/lento", {}, 0.3)
    assert exc.value.kind == "timeout"


def test_a_refused_connection_is_a_network_error():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]  # puerto libre: nadie escucha al cerrarlo
    with pytest.raises(FetchError) as exc:
        fetch(f"http://127.0.0.1:{port}/", {}, 15)  # Windows reintenta ~2 s antes de rechazar
    assert exc.value.kind == "network"


def test_post_sends_utf8_json_with_its_content_type(server):
    assert post_json(f"{server}/", {"query": "educación"}, {"Authorization": "Bearer x"}, 5) == b'{"results": []}'
    assert Handler.seen["Content-Type"] == "application/json"
    assert Handler.seen["Authorization"] == "Bearer x"
    assert json.loads(Handler.body.decode("utf-8")) == {"query": "educación"}


def test_post_errors_are_classified_like_get(server):
    with pytest.raises(FetchError) as exc:
        post_json(f"{server}/cupo", {}, {}, 5)
    assert (exc.value.kind, exc.value.status) == ("http", 432)
