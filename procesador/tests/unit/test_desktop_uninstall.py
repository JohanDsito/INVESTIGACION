"""Al desinstalar: cerrar la sesión en el servidor si hay conexión y borrar los datos del programa
en este PC, sin tocar nada más (CLAUDE.md §20, tarea 5). Actualizar no pasa por aquí."""

from datetime import datetime, timedelta, timezone

from processor.desktop import entry
from processor.desktop.client import LoginError
from processor.desktop.pending import Pending, PendingStore
from processor.desktop.session import Session, SessionStore

EXPIRES = datetime.now(timezone.utc) + timedelta(days=30)


def _base(tmp_path):
    base = tmp_path / "processor"
    SessionStore(base / "sesion.bin", protect=lambda b: b, unprotect=lambda b: b).save(
        Session("https://api.example.org", "tok-secreto", "luis.caicedo", EXPIRES))
    PendingStore(base / "pendiente.json").save(Pending("C:/x.pdf", {}, None))
    (base / "envios" / "abc").mkdir(parents=True)
    (base / "envios" / "abc" / "pagina.json").write_text("{}")
    (base / "registro").mkdir()
    (base / "registro" / "envios.log").write_text("línea\n")
    (base / "tessdata").mkdir()  # de otro uso del procesador: no se toca
    (base / "tessdata" / "spa.traineddata").write_bytes(b"x")
    return base


def test_forget_revokes_and_deletes_only_the_program_data(tmp_path):
    base = _base(tmp_path)
    calls = []
    entry.forget_this_pc(base, logout_fn=lambda url, token, app_version: calls.append((url, token)),
                         unprotect=lambda b: b)  # fmt: skip
    assert calls == [("https://api.example.org", "tok-secreto")]
    assert sorted(p.name for p in base.iterdir()) == ["tessdata"]
    assert (base / "tessdata" / "spa.traineddata").exists()


def test_forget_without_connection_still_deletes(tmp_path):
    base = _base(tmp_path)

    def offline(url, token, app_version):
        raise LoginError("No se pudo conectar con el servidor.")

    entry.forget_this_pc(base, logout_fn=offline, unprotect=lambda b: b)
    assert sorted(p.name for p in base.iterdir()) == ["tessdata"]


def test_forget_with_nothing_saved(tmp_path):
    entry.forget_this_pc(tmp_path / "no-existe", logout_fn=lambda *a, **k: None)


def test_command_line_option(monkeypatch, tmp_path):
    seen = []
    monkeypatch.setattr(entry, "default_base_dir", lambda: tmp_path)
    monkeypatch.setattr(entry, "forget_this_pc", lambda base, **kw: seen.append(base))
    monkeypatch.setattr(entry, "open_window", lambda base, args: None)
    assert entry.main(["--cerrar-sesion"]) == 0
    assert seen == [tmp_path]


def test_check_option_writes_the_log_and_sets_the_exit_code(monkeypatch, tmp_path):
    monkeypatch.setattr(entry, "default_base_dir", lambda: tmp_path)
    monkeypatch.setattr(entry, "run_check", lambda base, log: type("R", (), {"ok": False})())
    assert entry.main(["--comprobar"]) == 1
    monkeypatch.setattr(entry, "run_check", lambda base, log: type("R", (), {"ok": True})())
    assert entry.main(["--comprobar"]) == 0
