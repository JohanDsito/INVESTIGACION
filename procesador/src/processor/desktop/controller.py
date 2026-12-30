"""Lógica de la ventana del programa del PC, sin tkinter (se prueba sin abrir ventanas).

La ventana llama a ``login``, ``send``, ``resume``, ``cancel``, ``logout`` y ``discard_pending``, y
cada 100 ms a ``drain()``, que devuelve lo que pasó en el hilo de trabajo como ``(tipo, dato)``:

- ``login_ok`` (Session) · ``login_failed`` (mensaje)
- ``progress`` (SendEvent) · ``sent`` (SendResult) · ``send_failed`` (mensaje) · ``cancelled`` (mensaje)
- ``expired`` (mensaje): la sesión venció o se cerró; vuelve a «Entrar» y el envío queda pendiente
- ``logged_out`` (mensaje)
- ``checked`` (CheckReport): resultado de «Comprobar instalación»

Un error inesperado del programa no se pierde: se dice en la ventana y queda en el registro local
(solo la etapa y el tipo de error, sin mensajes que podrían llevar datos).

El trabajo lento (red, procesar) corre en otro hilo (``run``); el estado se cambia solo en ``drain``,
desde el hilo de la ventana.
"""

from __future__ import annotations

import platform
import queue
import re
import shutil
import threading
from collections.abc import Callable
from enum import Enum
from pathlib import Path

from processor.desktop import client
from processor.desktop.pending import Pending, PendingStore
from processor.desktop.session import Session, SessionStore
from processor.desktop.selfcheck import CheckReport, failed_report, run_check
from processor.send import (LOG_DIR, LOG_NAME, SENDS_DIR, SendCancelled, SendError, SendLog, clean_metadata, error_cause,
                            send)

DOC_ID = re.compile(r"^DOC-\d{3,}$")


class Screen(str, Enum):
    LOGIN = "login"
    SEND = "send"


class FormError(Exception):
    """Un dato del formulario no sirve; se dice antes de conectar.

    ``field``: el campo que falla (``pdf``, ``doc_id`` o uno de la ficha), para llevar la vista y el foco a él.
    """

    def __init__(self, message: str, field: str | None = None) -> None:
        super().__init__(message)
        self.field = field


def _thread(fn: Callable[[], None]) -> None:
    threading.Thread(target=fn, daemon=True).start()


class Controller:
    def __init__(
        self,
        *,
        base_dir: Path,
        api_url: str,
        app_version: str,
        sessions: SessionStore,
        pending: PendingStore,
        login_fn: Callable[..., Session] = client.login,
        logout_fn: Callable[..., None] = client.logout,
        send_fn: Callable[..., object] = send,
        run: Callable[[Callable[[], None]], None] = _thread,
        device_name: str | None = None,
        log: SendLog | None = None,
        check_fn: Callable[..., CheckReport] = run_check,
    ) -> None:
        self.base_dir = Path(base_dir)
        self.api_url = api_url
        self.app_version = app_version
        self._sessions, self._pending = sessions, pending
        self._login_fn, self._logout_fn, self._send_fn, self._run = login_fn, logout_fn, send_fn, run
        self.device_name = device_name if device_name is not None else (platform.node() or "PC")
        self._queue: queue.Queue = queue.Queue()
        self._stop = threading.Event()
        self.screen = Screen.LOGIN
        self.session: Session | None = None
        self.last_username: str | None = None  # para no hacerlo escribir de nuevo tras una sesión vencida
        self.pending_item: Pending | None = None
        self.sending = False
        self.busy = False  # entrando o cerrando sesión
        self.checking = False  # «Comprobar instalación» en curso
        self._log = log or SendLog(self.base_dir / LOG_DIR / LOG_NAME)
        self._check_fn = check_fn

    def log_error(self, stage: str, error: BaseException) -> None:
        """Anota un error inesperado: solo la etapa y el tipo (el mensaje podría llevar datos)."""
        try:
            self._log.write("error_programa", etapa=stage, tipo_error=type(error).__name__, causa=error_cause(error))
        except OSError:
            pass  # sin disco no hay registro; la ventana igual lo dice

    # --- Inicio y sesión -------------------------------------------------------------------------

    def start(self) -> Screen:
        self.session = self._sessions.load()
        self.pending_item = self._pending.load()
        self.screen = Screen.SEND if self.session else Screen.LOGIN
        return self.screen

    def login(self, username: str, password: str) -> None:
        username = username.strip()
        if not username:
            raise FormError("Escribe tu usuario.")
        if not password:
            raise FormError("Escribe tu contraseña.")
        if self.busy:
            return
        self.busy = True

        def work() -> None:
            try:
                session = self._login_fn(self.api_url, username, password, device_name=self.device_name,
                                         app_version=self.app_version)  # fmt: skip
            except client.LoginError as exc:
                self._queue.put(("login_failed", str(exc)))
                return
            except Exception as exc:  # error del programa: se dice y se anota
                self.log_error("entrar", exc)
                self._queue.put(("login_failed", f"Error inesperado del programa ({type(exc).__name__}). "
                                 "Vuelve a intentarlo; si se repite, avisa al desarrollador."))  # fmt: skip
                return
            self._queue.put(("login_ok", session))

        self._run(work)

    def logout(self) -> None:
        if self.busy or self.sending or self.session is None:
            return
        self.busy = True
        token = self.session.token

        def work() -> None:
            try:
                self._logout_fn(self.api_url, token, app_version=self.app_version)
            except Exception as exc:
                if not isinstance(exc, client.LoginError):
                    self.log_error("cerrar_sesion", exc)
                self._queue.put(("logged_out", "Cerraste la sesión en este PC, pero no se pudo avisar al servidor "
                                 "(sin conexión). El acceso guardado se borró de este PC."))  # fmt: skip
                return
            self._queue.put(("logged_out", "Cerraste la sesión en este PC."))

        self._run(work)

    # --- Envío -------------------------------------------------------------------------------------

    def _check(self, pdf_path: str, metadata: dict, doc_id: str | None) -> tuple[str, dict, str | None]:
        if self.sending:
            raise FormError("Ya hay un envío en curso: espera a que termine o cancélalo.")
        if self.checking:
            raise FormError("Espera a que termine la comprobación de la instalación.")
        if self.session is None:
            raise FormError("Entra con tu usuario y contraseña antes de enviar.")
        pdf_path = (pdf_path or "").strip()
        if not pdf_path:
            raise FormError("Elige el PDF que quieres enviar.", "pdf")
        if not Path(pdf_path).is_file():
            raise FormError(f"No existe el archivo: {pdf_path}", "pdf")
        for key, value in (metadata or {}).items():  # campo por campo, para decir cuál falla
            try:
                clean_metadata({key: value})
            except SendError as exc:
                raise FormError(str(exc), key) from None
        form = clean_metadata(metadata)
        doc = (doc_id or "").strip().upper() or None
        if doc is not None and not DOC_ID.match(doc):
            raise FormError("El DOC_ID debe ser DOC- seguido de 3 o más dígitos (por ejemplo, DOC-012).", "doc_id")
        return pdf_path, form, doc

    def send(self, pdf_path: str, metadata: dict, doc_id: str | None) -> None:
        pdf_path, form, doc = self._check(pdf_path, metadata, doc_id)
        self.pending_item = Pending(pdf_path, form, doc)
        self._pending.save(self.pending_item)
        self._start_send(pdf_path, form, doc)

    def resume(self) -> None:
        item = self.pending_item
        if item is None:
            raise FormError("No hay ningún envío sin terminar.")
        pdf_path, form, doc = self._check(item.pdf_path, item.metadata, item.doc_id)
        self._start_send(pdf_path, form, doc)

    def _start_send(self, pdf_path: str, form: dict, doc: str | None) -> None:
        session = self.session
        self.sending = True
        self._stop.clear()

        def work() -> None:
            try:
                result = self._send_fn(
                    pdf_path, api_url=self.api_url, token=session.token, metadata=form, doc_id=doc,
                    base_dir=self.base_dir, app_version=self.app_version, should_stop=self._stop.is_set,
                    on_event=lambda event: self._queue.put(("progress", event)),
                )  # fmt: skip
            except SendCancelled as exc:
                self._queue.put(("cancelled", str(exc)))
            except SendError as exc:
                self._queue.put(("expired" if exc.status == 401 else "send_failed", str(exc)))
            except Exception as exc:  # error del programa: la ventana no se cae y lo dice
                self.log_error("envio", exc)
                self._queue.put(("send_failed", f"Error inesperado del programa ({type(exc).__name__}). "
                                 "Lo ya procesado se conserva; si se repite, avisa al desarrollador."))  # fmt: skip
            else:
                self._queue.put(("sent", result))

        self._run(work)

    def cancel(self) -> None:
        if self.sending:
            self._stop.set()

    # --- Comprobar instalación -----------------------------------------------------------------------

    def check(self) -> None:
        if self.sending:
            raise FormError("Espera a que termine el envío para comprobar la instalación.")
        if self.checking:
            return
        self.checking = True

        def work() -> None:
            try:
                report = self._check_fn(self.base_dir, log=self._log)
            except Exception as exc:
                self.log_error("comprobacion", exc)
                report = failed_report(exc)
            self._queue.put(("checked", report))

        self._run(work)

    def discard_pending(self) -> None:
        """Olvida el envío sin terminar y borra lo procesado (la carpeta de envíos a medias)."""
        if self.sending:
            raise FormError("No se puede descartar mientras se envía.")
        self._pending.clear()
        self.pending_item = None
        self._remove_sends()

    def _remove_sends(self) -> None:
        folder = self.base_dir / SENDS_DIR
        if folder.is_dir():
            shutil.rmtree(folder, ignore_errors=True)

    # --- Lo que pasó en el hilo de trabajo -----------------------------------------------------------

    def drain(self) -> list[tuple[str, object]]:
        out: list[tuple[str, object]] = []
        while True:
            try:
                kind, data = self._queue.get_nowait()
            except queue.Empty:
                return out
            self._apply(kind, data)
            out.append((kind, data))

    def _apply(self, kind: str, data: object) -> None:
        if kind == "login_ok":
            self.busy = False
            self.session = data
            self._sessions.save(data)
            self.screen = Screen.SEND
        elif kind == "login_failed":
            self.busy = False
        elif kind == "logged_out":
            self.busy = False
            self.last_username = self.session.username if self.session else self.last_username
            self._sessions.clear()
            self.session = None
            self.screen = Screen.LOGIN
        elif kind == "sent":
            self.sending = False
            self._pending.clear()
            self.pending_item = None
            self._remove_sends()  # sin envíos a medias: no queda nada procesado en el PC
        elif kind == "checked":
            self.checking = False
        elif kind in ("send_failed", "cancelled"):
            self.sending = False
        elif kind == "expired":
            self.sending = False
            self.last_username = self.session.username if self.session else self.last_username
            self._sessions.clear()
            self.session = None
            self.screen = Screen.LOGIN
