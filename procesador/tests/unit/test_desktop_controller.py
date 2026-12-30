"""Lógica de la ventana del programa del PC, sin tkinter (CLAUDE.md §20, tarea 4).

El envío y la entrada son falsos; el hilo de trabajo se ejecuta en el mismo hilo (``run``), así que
``drain()`` devuelve enseguida todo lo que pasó.
"""

from datetime import datetime, timedelta, timezone

import pytest

from processor.desktop.client import LoginError
from processor.desktop.controller import Controller, FormError, Screen
from processor.desktop.pending import Pending, PendingStore
from processor.desktop.session import Session, SessionStore
from processor.send import SendCancelled, SendError, SendEvent, SendResult, work_dir_for

API = "https://api.example.org"


def _session(days=90):
    return Session(api_url=API, token="tok", username="luis.caicedo",
                   expires_at=datetime.now(timezone.utc) + timedelta(days=days))  # fmt: skip


class Fakes:
    def __init__(self):
        self.login_calls = []
        self.logout_calls = []
        self.send_calls = []
        self.login_result = _session()
        self.send_result = SendResult("loaded", "DOC-064", "Subido: DOC-064 · 5 páginas · 7 fragmentos.", 5, 7)
        self.send_error = None
        self.logout_error = None

    def login(self, api_url, username, password, *, device_name, app_version):
        self.login_calls.append((api_url, username, password, device_name, app_version))
        if isinstance(self.login_result, Exception):
            raise self.login_result
        return self.login_result

    def logout(self, api_url, token, *, app_version):
        self.logout_calls.append(token)
        if self.logout_error:
            raise self.logout_error

    def send(self, pdf_path, **kw):
        self.send_calls.append((pdf_path, kw))
        kw["on_event"](SendEvent("process", "Procesando la página 1 de 5", 1, 5, False, False))
        if kw["should_stop"]():
            raise SendCancelled("Se canceló.")
        if self.send_error:
            raise self.send_error
        return self.send_result


@pytest.fixture
def env(tmp_path):
    fakes = Fakes()
    sessions = SessionStore(tmp_path / "sesion.bin", protect=lambda b: b, unprotect=lambda b: b)
    pending = PendingStore(tmp_path / "pendiente.json")
    pdf = tmp_path / "Informe.pdf"
    pdf.write_bytes(b"%PDF-1.4 prueba")
    controller = Controller(
        base_dir=tmp_path, api_url=API, app_version="0.6.0", sessions=sessions, pending=pending,
        login_fn=fakes.login, logout_fn=fakes.logout, send_fn=fakes.send, run=lambda fn: fn(),
        device_name="PORTATIL-DELL",
    )  # fmt: skip
    return {"c": controller, "f": fakes, "sessions": sessions, "pending": pending, "pdf": pdf, "base": tmp_path}


def kinds(messages):
    return [m[0] for m in messages]


# --- Entrar -----------------------------------------------------------------------------------------


def test_without_a_saved_session_it_starts_on_login(env):
    assert env["c"].start() == Screen.LOGIN


def test_with_a_saved_session_it_starts_on_send(env):
    env["sessions"].save(_session())
    assert env["c"].start() == Screen.SEND
    assert env["c"].session.username == "luis.caicedo"


def test_login_saves_the_session_and_never_the_password(env):
    c, f = env["c"], env["f"]
    c.start()
    c.login("luis.caicedo", "una contraseña larga")
    assert kinds(c.drain()) == ["login_ok"]
    assert c.screen == Screen.SEND
    assert f.login_calls == [(API, "luis.caicedo", "una contraseña larga", "PORTATIL-DELL", "0.6.0")]
    raw = (env["base"] / "sesion.bin").read_bytes()
    assert b"una contrase" not in raw
    assert env["sessions"].load().token == "tok"


def test_login_errors_stay_on_login_with_the_message(env):
    c, f = env["c"], env["f"]
    c.start()
    f.login_result = LoginError("Usuario o contraseña incorrectos.", status=401)
    c.login("luis.caicedo", "mala")
    assert c.drain() == [("login_failed", "Usuario o contraseña incorrectos.")]
    assert c.screen == Screen.LOGIN and env["sessions"].load() is None


def test_empty_username_or_password_is_checked_before_connecting(env):
    c, f = env["c"], env["f"]
    c.start()
    with pytest.raises(FormError, match="usuario"):
        c.login("  ", "x")
    with pytest.raises(FormError, match="contraseña"):
        c.login("luis", "")
    assert f.login_calls == []


# --- Enviar -----------------------------------------------------------------------------------------


def _logged(env):
    env["sessions"].save(_session())
    env["c"].start()
    return env["c"]


def test_send_passes_the_form_and_clears_the_pending_item_when_done(env):
    c, f = _logged(env), env["f"]
    leftover = env["base"] / "envios" / "0123456789abcdef"
    leftover.mkdir(parents=True)
    c.send(str(env["pdf"]), {"title": "  Informe  ", "authors": "", "year_period": "2024", "institution": ""}, " doc-012 ")
    messages = c.drain()
    assert kinds(messages) == ["progress", "sent"]
    path, kw = f.send_calls[0]
    assert path == str(env["pdf"])
    assert kw["metadata"] == {"title": "Informe", "year_period": "2024"}
    assert kw["doc_id"] == "DOC-012" and kw["token"] == "tok" and kw["app_version"] == "0.6.0"
    assert kw["base_dir"] == env["base"]
    assert env["pending"].load() is None
    assert not (env["base"] / "envios").exists()  # sin envíos a medias, no queda nada
    assert c.sending is False


def test_the_form_is_checked_before_sending(env):
    c, f = _logged(env), env["f"]
    with pytest.raises(FormError, match="Elige el PDF"):
        c.send("", {}, "")
    with pytest.raises(FormError, match="No existe"):
        c.send(str(env["base"] / "no.pdf"), {}, "")
    with pytest.raises(FormError, match="DOC_ID"):
        c.send(str(env["pdf"]), {}, "DOC-12")
    with pytest.raises(FormError, match="título"):
        c.send(str(env["pdf"]), {"title": "x" * 1001}, "")
    assert f.send_calls == []


def test_a_form_error_says_which_field_fails(env):
    # La ventana lleva la vista y el foco a ese campo (CLAUDE.md §20, tarea 6).
    c = _logged(env)
    cases = [(("", {}, ""), "pdf"), ((str(env["base"] / "no.pdf"), {}, ""), "pdf"),
             ((str(env["pdf"]), {"authors": "a" * 501}, ""), "authors"),
             ((str(env["pdf"]), {"title": "bien", "institution": "i" * 501}, ""), "institution"),
             ((str(env["pdf"]), {}, "DOC-12"), "doc_id")]  # fmt: skip
    for args, field in cases:
        with pytest.raises(FormError) as caught:
            c.send(*args)
        assert caught.value.field == field
    c.sending = True
    with pytest.raises(FormError) as caught:
        c.send(str(env["pdf"]), {}, "")
    assert caught.value.field is None  # no es de un campo


def test_a_failed_send_keeps_the_pending_item_and_resume_reuses_it(env):
    c, f = _logged(env), env["f"]
    f.send_error = SendError("No se pudo subir el PDF. Vuelve a intentarlo: lo ya procesado se conserva.")
    c.send(str(env["pdf"]), {"title": "Informe"}, "DOC-012")
    assert c.drain()[-1] == ("send_failed", "No se pudo subir el PDF. Vuelve a intentarlo: lo ya procesado se conserva.")
    assert env["pending"].load() == Pending(str(env["pdf"]), {"title": "Informe"}, "DOC-012")

    c2 = Controller(base_dir=env["base"], api_url=API, app_version="0.6.0", sessions=env["sessions"],
                    pending=env["pending"], login_fn=f.login, logout_fn=f.logout, send_fn=f.send,
                    run=lambda fn: fn(), device_name="PORTATIL-DELL")  # fmt: skip
    c2.start()
    assert c2.pending_item == Pending(str(env["pdf"]), {"title": "Informe"}, "DOC-012")
    f.send_error = None
    c2.resume()
    assert kinds(c2.drain())[-1] == "sent"
    assert f.send_calls[-1][1]["doc_id"] == "DOC-012" and env["pending"].load() is None


def test_resume_without_the_pdf_says_so(env):
    c, f = _logged(env), env["f"]
    env["pending"].save(Pending(str(env["base"] / "movido.pdf"), {}, None))
    c.start()
    with pytest.raises(FormError, match="No existe"):
        c.resume()
    assert f.send_calls == []


def test_discard_removes_the_pending_item_and_the_work_folders(env):
    c = _logged(env)
    env["pending"].save(Pending(str(env["pdf"]), {}, None))
    work = work_dir_for(env["base"], "ab" * 32)
    work.mkdir(parents=True)
    c.start()
    c.discard_pending()
    assert env["pending"].load() is None and c.pending_item is None
    assert not (env["base"] / "envios").exists()


def test_cancel_stops_the_send_and_keeps_the_pending_item(env):
    c, f = _logged(env), env["f"]
    original = f.send

    def send_and_cancel(pdf_path, **kw):
        c.cancel()  # el usuario pulsa «Cancelar» mientras trabaja
        return original(pdf_path, **kw)

    c._send_fn = send_and_cancel
    c.send(str(env["pdf"]), {}, "")
    assert kinds(c.drain()) == ["progress", "cancelled"]
    assert env["pending"].load() is not None and c.sending is False


def test_an_expired_session_during_send_goes_back_to_login(env):
    c, f = _logged(env), env["f"]
    f.send_error = SendError("La sesión de este PC venció o se cerró: vuelve a entrar.", status=401)
    c.send(str(env["pdf"]), {}, "")
    messages = c.drain()
    assert messages[-1] == ("expired", "La sesión de este PC venció o se cerró: vuelve a entrar.")
    assert c.screen == Screen.LOGIN and c.session is None and env["sessions"].load() is None
    assert env["pending"].load() is not None  # al volver a entrar se puede continuar


def test_already_in_the_library_is_a_normal_result(env):
    c, f = _logged(env), env["f"]
    f.send_result = SendResult("already_loaded", "DOC-064", "Este PDF ya está en tu biblioteca como DOC-064.")
    c.send(str(env["pdf"]), {}, "")
    assert c.drain()[-1][0] == "sent" and env["pending"].load() is None


def test_only_one_send_at_a_time(env):
    c = _logged(env)
    c.sending = True
    with pytest.raises(FormError, match="Ya hay un envío"):
        c.send(str(env["pdf"]), {}, "")


# --- Cerrar sesión ----------------------------------------------------------------------------------


def test_logout_revokes_on_the_server_and_removes_the_file(env):
    c, f = _logged(env), env["f"]
    c.logout()
    assert c.drain() == [("logged_out", "Cerraste la sesión en este PC.")]
    assert f.logout_calls == ["tok"] and env["sessions"].load() is None and c.screen == Screen.LOGIN


def test_logout_without_network_removes_the_file_anyway_and_says_so(env):
    c, f = _logged(env), env["f"]
    f.logout_error = LoginError("No se pudo conectar con el servidor.")
    c.logout()
    [(kind, text)] = c.drain()
    assert kind == "logged_out" and "no se pudo avisar al servidor" in text
    assert env["sessions"].load() is None and c.screen == Screen.LOGIN


# --- Errores inesperados y «Comprobar instalación» (tarea 5) ----------------------------------------


def _with_log(env):
    from processor.send import SendLog

    log = SendLog(env["base"] / "registro" / "envios.log")
    env["c"]._log = log
    return env["base"] / "registro" / "envios.log"


def test_unexpected_login_error_is_shown_and_logged(env):
    c, f = env["c"], env["f"]
    log = _with_log(env)
    c.start()
    f.login_result = RuntimeError("detalle interno")
    c.login("luis.caicedo", "una contraseña larga")
    (kind, message), = c.drain()
    assert kind == "login_failed" and "Error inesperado del programa (RuntimeError)" in message
    assert not c.busy
    text = log.read_text(encoding="utf-8")
    assert "etapa=entrar" in text and "tipo_error=RuntimeError" in text and "detalle interno" not in text


def test_unexpected_logout_error_still_closes_on_this_pc(env):
    c, f = env["c"], env["f"]
    log = _with_log(env)
    env["sessions"].save(_session())
    c.start()
    f.logout_error = RuntimeError("x")
    c.logout()
    assert kinds(c.drain()) == ["logged_out"]
    assert c.session is None and c.screen == Screen.LOGIN
    assert "etapa=cerrar_sesion" in log.read_text(encoding="utf-8")


def test_unexpected_send_error_is_logged(env):
    c, f = env["c"], env["f"]
    log = _with_log(env)
    env["sessions"].save(_session())
    c.start()
    f.send_error = KeyError("y")
    c.send(str(env["pdf"]), {}, None)
    assert kinds(c.drain())[-1] == "send_failed"
    assert "etapa=envio" in log.read_text(encoding="utf-8") and "tipo_error=KeyError" in log.read_text(encoding="utf-8")


def test_check_runs_in_the_worker_and_reports(env):
    c = env["c"]
    reports = []
    c._check_fn = lambda base, log: reports.append(base) or "informe"
    c.check()
    assert c.drain() == [("checked", "informe")] and reports == [env["base"]]
    assert not c.checking


def test_check_is_refused_during_a_send(env):
    c = env["c"]
    c.sending = True
    with pytest.raises(FormError, match="Espera a que termine el envío"):
        c.check()


def test_unexpected_check_error_is_reported(env):
    c = env["c"]
    _with_log(env)

    def boom(base, log):
        raise OSError("disco")

    c._check_fn = boom
    c.check()
    (kind, report), = c.drain()
    assert kind == "checked" and not report.ok and "OSError" in report.summary
