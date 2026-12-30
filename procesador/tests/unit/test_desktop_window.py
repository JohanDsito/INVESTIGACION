"""Ventana del programa del PC (tkinter), con la lógica real y la red falsa (CLAUDE.md §20, tarea 4).

La ventana se crea sin mostrarla; el hilo de trabajo corre en el mismo hilo y ``poll_once`` hace lo
que la ventana hace cada 100 ms.
"""

import time
from datetime import datetime, timedelta, timezone

import pytest

tk = pytest.importorskip("tkinter")

from processor.desktop.app import DesktopApp, spanish_date  # noqa: E402
from processor.desktop.client import LoginError  # noqa: E402
from processor.desktop.controller import Controller  # noqa: E402
from processor.desktop.pending import Pending, PendingStore  # noqa: E402
from processor.desktop.session import Session, SessionStore  # noqa: E402
from processor.desktop.selfcheck import CheckItem, CheckReport  # noqa: E402
from processor.send import SendError, SendEvent, SendResult  # noqa: E402

EXPIRES = datetime(2027, 3, 29, 15, 0, tzinfo=timezone.utc)


class Net:
    def __init__(self):
        self.login_result = Session("https://api.example.org", "tok", "luis.caicedo", datetime.now(timezone.utc) + timedelta(days=90))
        self.send_error = None
        self.sent = []

    def login(self, api_url, username, password, *, device_name, app_version):
        if isinstance(self.login_result, Exception):
            raise self.login_result
        return self.login_result

    def logout(self, api_url, token, *, app_version):
        pass

    def send(self, pdf_path, **kw):
        self.sent.append((pdf_path, kw))
        kw["on_event"](SendEvent("process", "Procesando la página 2 de 4", 2, 4, False, False))
        if self.send_error:
            raise self.send_error
        return SendResult("loaded", "DOC-064", "Subido: DOC-064 · 4 páginas · 5 fragmentos.", 4, 5,
                          ("DOC-064 lo asignó el sistema (documento nuevo).",))  # fmt: skip


def _new_root() -> tk.Tk:
    # En este PC, Tcl a veces no logra leer su propio init.tcl o tk.tcl («couldn't read file … No error»)
    # en medio de la suite completa (visto el 29 dic. 2026; el archivo solo pasa siempre). Se reintenta antes
    # de omitir, para que un fallo pasajero no esconda la prueba.
    for attempt in range(5):
        try:
            return tk.Tk()
        except tk.TclError as exc:
            error = exc
            time.sleep(0.2 * (attempt + 1))
    pytest.skip(f"tkinter sin pantalla: {error}")


CHECK_REPORT = CheckReport(ok=True, summary="Todo está listo: el programa puede procesar documentos y leer escaneos.",
                           items=(CheckItem("programa", True, "Versión del programa: 0.7.0."),
                                  CheckItem("lector", True, "Lector de escaneos: incluido en el programa (Tesseract 5.5.6).")),
                           seconds=1.0)  # fmt: skip


@pytest.fixture
def make(tmp_path):
    roots = []
    net = Net()
    sessions = SessionStore(tmp_path / "sesion.bin", protect=lambda b: b, unprotect=lambda b: b)
    pending = PendingStore(tmp_path / "pendiente.json")
    pdf = tmp_path / "Informe de la secretaría.pdf"
    pdf.write_bytes(b"%PDF-1.4 prueba")
    confirms = []
    infos, errors = [], []

    def build(answer=True):
        root = _new_root()
        root.withdraw()
        roots.append(root)
        controller = Controller(base_dir=tmp_path, api_url="https://api.example.org", app_version="0.6.0",
                                sessions=sessions, pending=pending, login_fn=net.login, logout_fn=net.logout,
                                send_fn=net.send, run=lambda fn: fn(), device_name="PC")  # fmt: skip
        controller._check_fn = lambda base, log: CHECK_REPORT
        app = DesktopApp(root, controller, ask_file=lambda **_: str(pdf),
                         confirm=lambda title, text: confirms.append(text) or answer, poll=False,
                         show_info=lambda title, text: infos.append((title, text)),
                         show_error=lambda title, text: errors.append((title, text)))  # fmt: skip
        root.update_idletasks()
        return app

    yield {"build": build, "net": net, "sessions": sessions, "pending": pending, "pdf": pdf, "confirms": confirms,
           "infos": infos, "errors": errors, "base": tmp_path}
    for root in roots:
        try:
            root.destroy()
        except tk.TclError:
            pass


def test_spanish_date():
    assert spanish_date(datetime(2027, 3, 29, 15, 0, tzinfo=timezone.utc)) in ("29 de marzo de 2027", "30 de marzo de 2027")


def test_login_screen_keyboard_order_and_enter(make):
    app = make["build"]()
    assert app.login_frame.winfo_manager() == "pack" and not app.send_frame.winfo_manager()
    assert app.initial_focus is app.username_entry
    # Tk solo recorre con Tab los widgets visibles: la ventana se muestra fuera de la pantalla.
    app.root.geometry("+-4000+-4000")
    app.root.deiconify()
    app.root.update()
    assert app.username_entry.tk_focusNext() is app.password_entry
    assert app.password_entry.tk_focusNext() is app.login_button
    assert app.password_entry.bind("<Return>") and app.username_entry.bind("<Return>")
    assert app.password_entry.cget("show") == "•"


def test_login_then_send_and_see_the_result(make):
    app = make["build"]()
    app.username_var.set("luis.caicedo")
    app.password_var.set("una contraseña larga")
    app.on_login()
    assert app.password_var.get() == ""  # no se queda en la ventana
    app.poll_once()
    assert app.send_frame.winfo_manager() == "pack"
    assert app.session_var.get().startswith("Sesión: luis.caicedo · vence el ")
    assert app.initial_focus is app.choose_button

    app.on_choose()
    assert app.file_var.get() == "Informe de la secretaría.pdf"
    app.field_vars["title"].set("Informe de gestión")
    app.doc_id_var.set("doc-012")
    app.on_send()
    assert app.progress_box.winfo_manager() == "grid"
    assert str(app.send_button.state()) and app.send_button.instate(["disabled"])
    app.poll_once()
    assert app.progress_box.winfo_manager() == ""
    assert "Subido: DOC-064" in app.result_var.get() and "Aviso: DOC-064 lo asignó" in app.result_var.get()
    # Tras subir, la ficha queda bloqueada hasta «Enviar otro» (para no volver a enviar el mismo archivo).
    assert app.send_button.instate(["disabled"]) and app.choose_button.instate(["disabled"])
    assert app.field_entries["title"].instate(["disabled"]) and app.logout_button.instate(["!disabled"])
    path, kw = make["net"].sent[0]
    assert kw["metadata"] == {"title": "Informe de gestión"} and kw["doc_id"] == "DOC-012"

    app.on_another()
    assert app.file_var.get() == "Ningún archivo elegido." and app.field_vars["title"].get() == ""
    assert app.send_button.instate(["!disabled"]) and app.choose_button.instate(["!disabled"])

    # Si se cierra la sesión con un resultado a la vista, al volver a entrar la ficha empieza vacía.
    app.on_send()
    app.poll_once()
    app.show_login()
    app.show_send()
    assert app.result_box.winfo_manager() == "" and app.send_button.instate(["!disabled"])


def test_login_error_is_shown_and_the_password_cleared(make):
    make["net"].login_result = LoginError("Usuario o contraseña incorrectos.", status=401)
    app = make["build"]()
    app.username_var.set("luis.caicedo")
    app.password_var.set("mala")
    app.on_login()
    app.poll_once()
    assert app.login_message.get() == "Usuario o contraseña incorrectos."
    assert app.login_frame.winfo_manager() == "pack" and app.login_button.instate(["!disabled"])


def test_form_errors_are_shown_without_sending(make):
    make["sessions"].save(Session("https://api.example.org", "tok", "luis.caicedo", EXPIRES + timedelta(days=3650)))
    app = make["build"]()
    app.on_send()
    assert "Elige el PDF" in app.form_message.get() and make["net"].sent == []


def test_failed_send_offers_to_continue_and_a_new_window_shows_the_pending_send(make):
    make["sessions"].save(Session("https://api.example.org", "tok", "luis.caicedo", EXPIRES + timedelta(days=3650)))
    make["net"].send_error = SendError("No se pudo subir el PDF. Vuelve a intentarlo: lo ya procesado se conserva.")
    app = make["build"]()
    app.on_choose()
    app.on_send()
    app.poll_once()
    assert "Vuelve a intentarlo" in app.form_message.get()
    assert app.pending_box.winfo_manager() == "grid" and "Informe de la secretaría.pdf" in app.pending_var.get()

    again = make["build"]()  # al abrir otra vez el programa
    assert again.pending_box.winfo_manager() == "grid" and again.initial_focus is again.resume_button
    make["net"].send_error = None
    again.on_resume()
    again.poll_once()
    assert "Subido: DOC-064" in again.result_var.get()
    assert again.pending_box.winfo_manager() == "" and make["pending"].load() is None


def test_discard_asks_first(make):
    make["sessions"].save(Session("https://api.example.org", "tok", "luis.caicedo", EXPIRES + timedelta(days=3650)))
    make["pending"].save(Pending(str(make["pdf"]), {}, None))
    app = make["build"](answer=False)
    app.on_discard()
    assert make["pending"].load() is not None and "Informe de la secretaría.pdf" in make["confirms"][0]
    app._confirm = lambda title, text: True
    app.on_discard()
    assert make["pending"].load() is None and app.pending_box.winfo_manager() == ""


def test_expired_session_goes_back_to_login_with_the_username(make):
    make["sessions"].save(Session("https://api.example.org", "tok", "luis.caicedo", EXPIRES + timedelta(days=3650)))
    make["net"].send_error = SendError("La sesión de este PC venció o se cerró: vuelve a entrar.", status=401)
    app = make["build"]()
    app.on_choose()
    app.on_send()
    app.poll_once()
    assert app.login_frame.winfo_manager() == "pack"
    assert app.username_var.get() == "luis.caicedo" and app.initial_focus is app.password_entry
    assert "pulsa «Continuar»" in app.login_message.get()


def test_logout_goes_back_to_login(make):
    make["sessions"].save(Session("https://api.example.org", "tok", "luis.caicedo", EXPIRES + timedelta(days=3650)))
    app = make["build"]()
    app.on_logout()
    app.poll_once()
    assert app.login_frame.winfo_manager() == "pack" and app.login_message.get() == "Cerraste la sesión en este PC."
    assert make["sessions"].load() is None


def test_help_menu_checks_the_installation(make):
    app = make["build"]()
    menu = app.help_menu
    labels = [menu.entrycget(i, "label") for i in range(menu.index("end") + 1)]
    assert labels == ["Comprobar instalación"]
    app.on_check()
    app.poll_once()
    (title, text), = make["infos"]
    assert title == "Comprobar instalación"
    assert text.startswith("Todo está listo") and "Lector de escaneos: incluido" in text


def test_check_during_a_send_says_to_wait(make):
    app = make["build"]()
    app.c.sending = True
    app.on_check()
    assert make["infos"] == [("Comprobar instalación", "Espera a que termine el envío para comprobar la instalación.")]


def test_window_errors_are_shown_and_logged(make):
    app = make["build"]()
    try:
        raise ZeroDivisionError("detalle interno")
    except ZeroDivisionError as exc:
        app.root.report_callback_exception(type(exc), exc, exc.__traceback__)
    (title, text), = make["errors"]
    assert "Ocurrió un error inesperado (ZeroDivisionError)" in text and "detalle interno" not in text
    log = (make["base"] / "registro" / "envios.log").read_text(encoding="utf-8")
    assert "error_programa" in log and "etapa=ventana" in log and "tipo_error=ZeroDivisionError" in log
