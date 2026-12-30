"""Ventana del programa del PC (tkinter): entrar, elegir el PDF, ficha, avance, resultado y salir.

Toda la lógica está en ``controller.Controller``; aquí solo se dibuja y se responde a los botones.
Cada 100 ms la ventana lee lo que pasó en el hilo de trabajo (``Controller.drain``), así nunca se
congela mientras procesa o sube.
"""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, font, messagebox, ttk

from processor.desktop.controller import Controller, FormError, Screen
from processor.desktop.selfcheck import CheckReport, report_text
from processor.send import SendEvent, SendResult

TITLE = "Enviar a mi biblioteca"
POLL_MS = 100
CHECK_TITLE = "Comprobar instalación"
WRAP = 520
MONTHS = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
          "noviembre", "diciembre")  # fmt: skip
FIELDS = (
    ("title", "Título", 1000),
    ("authors", "Autor(es) / institución", 500),
    ("year_period", "Año / período", 100),
    ("institution", "Organismo / institución / revista", 500),
)


def spanish_date(value: datetime) -> str:
    local = value.astimezone()
    return f"{local.day} de {MONTHS[local.month - 1]} de {local.year}"


class DesktopApp:
    def __init__(
        self,
        root: tk.Tk,
        controller: Controller,
        *,
        ask_file: Callable[..., str] = filedialog.askopenfilename,
        confirm: Callable[[str, str], bool] = messagebox.askyesno,
        show_info: Callable[[str, str], object] = messagebox.showinfo,
        show_error: Callable[[str, str], object] = messagebox.showerror,
        poll: bool = True,
    ) -> None:
        self.root, self.c = root, controller
        self._ask_file, self._confirm = ask_file, confirm
        self._show_info, self._show_error = show_info, show_error
        # Sin consola: un error en la ventana se dice con palabras y queda en el registro local.
        root.report_callback_exception = self._on_tk_error
        self._closing = False
        root.title(TITLE)
        root.minsize(560, 420)
        for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont"):
            font.nametofont(name, root=root).configure(size=11)
        style = ttk.Style(root)
        style.configure("Heading.TLabel", font=(font.nametofont("TkDefaultFont", root=root).actual("family"), 14, "bold"))
        style.configure("Error.TLabel", foreground="#9B1C1C")
        style.configure("Ok.TLabel", foreground="#1F5F2B")
        root.protocol("WM_DELETE_WINDOW", self.on_close)

        menubar = tk.Menu(root)
        self.help_menu = tk.Menu(menubar, tearoff=False)
        self.help_menu.add_command(label="Comprobar instalación", command=self.on_check)
        menubar.add_cascade(label="Ayuda", menu=self.help_menu, underline=0)  # Alt+A
        root.configure(menu=menubar)

        self.login_frame = ttk.Frame(root, padding=24)
        self.send_frame = ttk.Frame(root, padding=24)
        self._build_login()
        self._build_send()
        if self.c.start() == Screen.SEND:
            self.show_send()
        else:
            self.show_login()
        if poll:
            root.after(POLL_MS, self._poll)

    # --- Pantalla «Entrar» ---------------------------------------------------------------------------

    def _build_login(self) -> None:
        f = self.login_frame
        ttk.Label(f, text="Entrar", style="Heading.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(f, text="Usa el mismo usuario y contraseña de la página web.", wraplength=WRAP).grid(
            row=1, column=0, sticky="w", pady=(4, 16))
        ttk.Label(f, text="Usuario").grid(row=2, column=0, sticky="w")
        self.username_var = tk.StringVar(master=self.root)
        self.username_entry = ttk.Entry(f, textvariable=self.username_var, width=40)
        self.username_entry.grid(row=3, column=0, sticky="we", pady=(2, 10))
        ttk.Label(f, text="Contraseña").grid(row=4, column=0, sticky="w")
        self.password_var = tk.StringVar(master=self.root)
        self.password_entry = ttk.Entry(f, textvariable=self.password_var, show="•", width=40)
        self.password_entry.grid(row=5, column=0, sticky="we", pady=(2, 14))
        self.login_button = ttk.Button(f, text="Entrar", command=self.on_login)
        self.login_button.grid(row=6, column=0, sticky="w")
        self.login_message = tk.StringVar(master=self.root)
        self.login_label = ttk.Label(f, textvariable=self.login_message, wraplength=WRAP)
        self.login_label.grid(row=7, column=0, sticky="w", pady=(14, 0))
        for widget in (self.username_entry, self.password_entry):
            widget.bind("<Return>", lambda _e: self.on_login())
        f.columnconfigure(0, weight=1)

    def show_login(self, message: str = "", *, error: bool = False) -> None:
        self.send_frame.pack_forget()
        self.login_frame.pack(fill="both", expand=True)
        self.password_var.set("")
        if self.c.last_username and not self.username_var.get():
            self.username_var.set(self.c.last_username)
        self.login_message.set(message)
        self.login_label.configure(style="Error.TLabel" if error else "TLabel")
        self.login_button.state(["!disabled"])
        target = self.password_entry if self.username_var.get() else self.username_entry
        self.initial_focus = target
        target.focus_set()

    def on_login(self) -> None:
        if self.c.busy:
            return
        try:
            self.c.login(self.username_var.get(), self.password_var.get())
        except FormError as exc:
            self.login_message.set(str(exc))
            self.login_label.configure(style="Error.TLabel")
            return
        self.password_var.set("")  # la contraseña no se queda en la ventana
        self.login_button.state(["disabled"])
        self.login_label.configure(style="TLabel")
        self.login_message.set("Entrando… La primera vez del día el servidor puede tardar hasta un minuto en despertar.")

    # --- Pantalla «Enviar» ---------------------------------------------------------------------------

    def _build_send(self) -> None:
        f = self.send_frame
        f.columnconfigure(1, weight=1)
        top = ttk.Frame(f)
        top.grid(row=0, column=0, columnspan=3, sticky="we")
        top.columnconfigure(0, weight=1)
        self.session_var = tk.StringVar(master=self.root)
        ttk.Label(top, textvariable=self.session_var, wraplength=360).grid(row=0, column=0, sticky="w")
        self.logout_button = ttk.Button(top, text="Cerrar sesión en este PC", command=self.on_logout)
        self.logout_button.grid(row=0, column=1, sticky="e")

        self.pending_box = ttk.LabelFrame(f, text="Envío sin terminar", padding=10)
        self.pending_var = tk.StringVar(master=self.root)
        ttk.Label(self.pending_box, textvariable=self.pending_var, wraplength=WRAP).grid(row=0, column=0, columnspan=2, sticky="w")
        self.resume_button = ttk.Button(self.pending_box, text="Continuar", command=self.on_resume)
        self.resume_button.grid(row=1, column=0, sticky="w", pady=(8, 0))
        self.discard_button = ttk.Button(self.pending_box, text="Descartar", command=self.on_discard)
        self.discard_button.grid(row=1, column=1, sticky="w", padx=(8, 0), pady=(8, 0))

        ttk.Label(f, text="Enviar un documento", style="Heading.TLabel").grid(row=2, column=0, columnspan=3,
                                                                           sticky="w", pady=(16, 8))  # fmt: skip
        self.pdf_path = ""
        self.choose_button = ttk.Button(f, text="Elegir PDF…", command=self.on_choose)
        self.choose_button.grid(row=3, column=0, sticky="w")
        self.file_var = tk.StringVar(master=self.root, value="Ningún archivo elegido.")
        ttk.Label(f, textvariable=self.file_var, wraplength=380).grid(row=3, column=1, columnspan=2, sticky="w", padx=(10, 0))

        ttk.Label(f, text="Ficha (opcional; la puedes completar después en la página web):", wraplength=WRAP).grid(
            row=4, column=0, columnspan=3, sticky="w", pady=(14, 4))
        self.field_vars: dict[str, tk.StringVar] = {}
        self.field_entries: dict[str, ttk.Entry] = {}
        row = 5
        for name, label, _limit in FIELDS:
            ttk.Label(f, text=label).grid(row=row, column=0, sticky="w", pady=3)
            var = tk.StringVar(master=self.root)
            entry = ttk.Entry(f, textvariable=var)
            entry.grid(row=row, column=1, columnspan=2, sticky="we", padx=(10, 0), pady=3)
            self.field_vars[name], self.field_entries[name] = var, entry
            row += 1
        ttk.Label(f, text="DOC_ID en tu matriz").grid(row=row, column=0, sticky="w", pady=3)
        self.doc_id_var = tk.StringVar(master=self.root)
        self.doc_id_entry = ttk.Entry(f, textvariable=self.doc_id_var, width=12)
        self.doc_id_entry.grid(row=row, column=1, sticky="w", padx=(10, 0), pady=3)
        ttk.Label(f, text="Solo si el documento ya está en la hoja 01 (p. ej., DOC-012). Si no, el sistema le da uno.",
                  wraplength=WRAP).grid(row=row + 1, column=0, columnspan=3, sticky="w")  # fmt: skip

        self.send_button = ttk.Button(f, text="Enviar", command=self.on_send)
        self.send_button.grid(row=row + 2, column=0, sticky="w", pady=(14, 0))
        self.form_message = tk.StringVar(master=self.root)
        self.form_label = ttk.Label(f, textvariable=self.form_message, style="Error.TLabel", wraplength=WRAP)
        self.form_label.grid(row=row + 3, column=0, columnspan=3, sticky="w", pady=(8, 0))

        self.progress_box = ttk.Frame(f)
        self.progress_box.columnconfigure(0, weight=1)
        self.status_var = tk.StringVar(master=self.root)
        ttk.Label(self.progress_box, textvariable=self.status_var, wraplength=WRAP).grid(row=0, column=0, columnspan=2, sticky="w")
        self.progress = ttk.Progressbar(self.progress_box, mode="determinate", maximum=100)
        self.progress.grid(row=1, column=0, sticky="we", pady=(6, 0))
        self.cancel_button = ttk.Button(self.progress_box, text="Cancelar", command=self.on_cancel)
        self.cancel_button.grid(row=1, column=1, sticky="e", padx=(10, 0), pady=(6, 0))

        self.result_box = ttk.Frame(f)
        self.result_var = tk.StringVar(master=self.root)
        self.result_label = ttk.Label(self.result_box, textvariable=self.result_var, wraplength=WRAP, style="Ok.TLabel")
        self.result_label.grid(row=0, column=0, sticky="w")
        self.another_button = ttk.Button(self.result_box, text="Enviar otro", command=self.on_another)
        self.another_button.grid(row=1, column=0, sticky="w", pady=(10, 0))
        self._feedback_row = row + 4

        self._sheet_widgets = [self.choose_button, *self.field_entries.values(), self.doc_id_entry, self.send_button]
        self._form_widgets = [self.choose_button, *self.field_entries.values(), self.doc_id_entry, self.send_button,
                              self.resume_button, self.discard_button, self.logout_button]  # fmt: skip

    def show_send(self) -> None:
        self.login_frame.pack_forget()
        self.send_frame.pack(fill="both", expand=True)
        session = self.c.session
        self.session_var.set(f"Sesión: {session.username} · vence el {spanish_date(session.expires_at)}" if session else "")
        self._refresh_pending()
        self._set_form_enabled(not self.c.sending)
        if self.result_box.winfo_manager():  # el resultado de la sesión anterior no se queda a la vista
            self.on_another()
        self.initial_focus = self.resume_button if self.c.pending_item else self.choose_button
        self.initial_focus.focus_set()

    def _refresh_pending(self) -> None:
        item = self.c.pending_item
        if item is None:
            self.pending_box.grid_forget()
            return
        self.pending_var.set(f"Hay un envío sin terminar de «{Path(item.pdf_path).name}». «Continuar» sigue donde quedó; "
                             "«Descartar» borra lo ya procesado.")  # fmt: skip
        self.pending_box.grid(row=1, column=0, columnspan=3, sticky="we", pady=(12, 0))

    def _set_form_enabled(self, enabled: bool) -> None:
        for widget in self._form_widgets:
            widget.state(["!disabled"] if enabled else ["disabled"])

    def on_choose(self) -> None:
        path = self._ask_file(title="Elige el PDF", filetypes=[("Documentos PDF", "*.pdf"), ("Todos los archivos", "*.*")])
        if path:
            self.pdf_path = str(path)
            self.file_var.set(Path(path).name)
            self.form_message.set("")
            self.field_entries["title"].focus_set()

    def _form(self) -> dict[str, str]:
        return {name: var.get() for name, var in self.field_vars.items()}

    def on_send(self) -> None:
        self._start(lambda: self.c.send(self.pdf_path, self._form(), self.doc_id_var.get()))

    def on_resume(self) -> None:
        self._start(self.c.resume)

    def _start(self, action: Callable[[], None]) -> None:
        try:
            action()
        except FormError as exc:
            self.form_message.set(str(exc))
            return
        self.form_message.set("")
        self.result_box.grid_forget()
        self._set_form_enabled(False)
        self.status_var.set("Empezando…")
        self.progress.configure(value=0)
        self.progress_box.grid(row=self._feedback_row, column=0, columnspan=3, sticky="we", pady=(14, 0))
        self.cancel_button.state(["!disabled"])
        self.cancel_button.focus_set()

    def on_cancel(self) -> None:
        self.c.cancel()
        self.cancel_button.state(["disabled"])
        self.status_var.set("Cancelando… se termina la página en curso.")

    def on_discard(self) -> None:
        item = self.c.pending_item
        if item is None:
            return
        if not self._confirm("Descartar el envío",
                             f"Se borrará lo ya procesado de «{Path(item.pdf_path).name}». ¿Descartarlo?"):  # fmt: skip
            return
        try:
            self.c.discard_pending()
        except FormError as exc:
            self.form_message.set(str(exc))
            return
        self._refresh_pending()
        self.choose_button.focus_set()

    def on_another(self) -> None:
        self.result_box.grid_forget()
        for widget in self._sheet_widgets:
            widget.state(["!disabled"])
        self.pdf_path = ""
        self.file_var.set("Ningún archivo elegido.")
        for var in self.field_vars.values():
            var.set("")
        self.doc_id_var.set("")
        self.choose_button.focus_set()

    def on_logout(self) -> None:
        if self.c.sending or self.c.busy:
            return
        self.logout_button.state(["disabled"])
        self.session_var.set("Cerrando la sesión…")
        self.c.logout()

    def on_close(self) -> None:
        if not self.c.sending:
            self.root.destroy()
            return
        if self._confirm("Cancelar el envío",
                         "Hay un envío en curso. ¿Cancelarlo y cerrar? Lo ya procesado se conserva para continuar después."):  # fmt: skip
            self._closing = True
            self.on_cancel()

    def on_check(self) -> None:
        try:
            self.c.check()
        except FormError as exc:
            self._show_info(CHECK_TITLE, str(exc))
            return
        self.help_menu.entryconfigure(0, state="disabled", label="Comprobando la instalación…")

    def _on_tk_error(self, exc_type, exc, tb) -> None:
        self.c.log_error("ventana", exc if isinstance(exc, BaseException) else exc_type())
        self._show_error(TITLE, f"Ocurrió un error inesperado ({exc_type.__name__}). Se anotó en el registro del "
                                "programa. Si se repite, avisa al desarrollador.")  # fmt: skip

    # --- Lo que llega del hilo de trabajo ----------------------------------------------------------

    def _poll(self) -> None:
        self.poll_once()
        if self.root.winfo_exists():
            self.root.after(POLL_MS, self._poll)

    def poll_once(self) -> None:
        for kind, data in self.c.drain():
            getattr(self, f"_on_{kind}")(data)
            if self._closing and not self.c.sending:
                self.root.destroy()
                return

    def _on_checked(self, report: CheckReport) -> None:
        self.help_menu.entryconfigure(0, state="normal", label="Comprobar instalación")
        (self._show_info if report.ok else self._show_error)(CHECK_TITLE, report_text(report))

    def _on_login_ok(self, _session) -> None:
        self.login_message.set("")
        self.show_send()

    def _on_login_failed(self, message: str) -> None:
        self.login_button.state(["!disabled"])
        self.login_message.set(message)
        self.login_label.configure(style="Error.TLabel")
        self.password_entry.focus_set()

    def _on_logged_out(self, message: str) -> None:
        self.show_login(message)

    def _on_progress(self, event: SendEvent) -> None:
        self.status_var.set(event.message)
        if event.stage == "load" or event.stage == "done":
            self.progress.configure(value=100)
        elif event.done is not None and event.total:
            self.progress.configure(value=100 * event.done / event.total)
        else:
            self.progress.configure(value=0)

    def _finish(self) -> None:
        self.progress_box.grid_forget()
        self._set_form_enabled(True)
        self._refresh_pending()

    def _on_sent(self, result: SendResult) -> None:
        self._finish()
        lines = [result.message or ""]
        lines += [f"Aviso: {w}" for w in result.warnings]
        self.result_var.set("\n".join(lines))
        self.result_label.configure(style="Ok.TLabel")
        self.result_box.grid(row=self._feedback_row, column=0, columnspan=3, sticky="we", pady=(14, 0))
        for widget in self._sheet_widgets:  # hasta «Enviar otro», para no volver a enviar el mismo archivo
            widget.state(["disabled"])
        self.another_button.focus_set()

    def _on_send_failed(self, message: str) -> None:
        self._finish()
        self.form_message.set(message)
        (self.resume_button if self.c.pending_item else self.send_button).focus_set()

    def _on_cancelled(self, message: str) -> None:
        self._finish()
        self.form_message.set(message)
        self.resume_button.focus_set()

    def _on_expired(self, message: str) -> None:
        self._finish()
        self.show_login(message + " Tu envío quedó guardado: al entrar, pulsa «Continuar».", error=True)
