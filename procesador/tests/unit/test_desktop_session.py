"""Sesión del programa del PC, guardada cifrada con DPAPI, y envío pendiente (CLAUDE.md §20, tarea 4)."""

import json
import sys
from datetime import datetime, timedelta, timezone

import pytest

from processor.desktop.pending import Pending, PendingStore
from processor.desktop.session import Session, SessionStore, protect, unprotect

TOKEN = "token-de-prueba-del-programa-0123456789abcdef"
windows_only = pytest.mark.skipif(sys.platform != "win32", reason="DPAPI solo existe en Windows")


def _session(days: int = 90) -> Session:
    return Session(api_url="https://api.example.org", token=TOKEN, username="luis.caicedo",
                   expires_at=datetime.now(timezone.utc) + timedelta(days=days))  # fmt: skip


@windows_only
def test_dpapi_round_trip_and_the_file_never_has_the_token_in_clear(tmp_path):
    assert unprotect(protect(b"hola")) == b"hola"
    store = SessionStore(tmp_path / "sesion.bin")
    session = _session()
    store.save(session)
    raw = (tmp_path / "sesion.bin").read_bytes()
    assert TOKEN.encode() not in raw and b"luis.caicedo" not in raw
    assert store.load() == session


@windows_only
def test_a_file_that_cannot_be_decrypted_is_ignored_and_removed(tmp_path):
    path = tmp_path / "sesion.bin"
    path.write_bytes(b"no es un archivo de DPAPI")
    assert SessionStore(path).load() is None
    assert not path.exists()


def test_an_expired_session_is_not_used(tmp_path):
    store = SessionStore(tmp_path / "sesion.bin", protect=lambda b: b[::-1], unprotect=lambda b: b[::-1])
    store.save(_session(days=-1))
    assert store.load() is None
    assert not (tmp_path / "sesion.bin").exists()


def test_clear_removes_the_file_and_load_without_file_is_none(tmp_path):
    store = SessionStore(tmp_path / "sesion.bin", protect=lambda b: b, unprotect=lambda b: b)
    assert store.load() is None
    store.save(_session())
    store.clear()
    assert not (tmp_path / "sesion.bin").exists()
    store.clear()  # sin archivo, no falla


def test_session_knows_when_it_expires():
    s = _session(days=1)
    assert not s.expired()
    assert s.expired(now=s.expires_at + timedelta(seconds=1))


def test_pending_round_trip_and_invalid_file(tmp_path):
    store = PendingStore(tmp_path / "pendiente.json")
    assert store.load() is None
    item = Pending(pdf_path=str(tmp_path / "Informe.pdf"), metadata={"title": "Título con tilde"}, doc_id="DOC-012")
    store.save(item)
    assert json.loads((tmp_path / "pendiente.json").read_text(encoding="utf-8"))["doc_id"] == "DOC-012"
    assert store.load() == item
    store.clear()
    assert store.load() is None
    (tmp_path / "pendiente.json").write_text("{roto", encoding="utf-8")
    assert store.load() is None
