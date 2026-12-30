"""Ventana del programa del PC (tkinter): entrar, elegir el PDF, ficha, avance, resultado y salir.

Toda la lógica está en ``controller.Controller``; aquí solo se dibuja y se responde a los botones.
Cada 100 ms la ventana lee lo que pasó en el hilo de trabajo (``Controller.drain``), así nunca se
congela mientras procesa o sube.
"""

from __future__ import annotations

import re
import tkinter as tk
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, font, messagebox, ttk

from processor.desktop import screen
from processor.desktop.controller import Controller, FormError, Screen
from processor.desktop.scroll import ScrollArea
from processor.desktop.selfcheck import CheckReport, report_text
from processor.send import SendEvent, SendResult

TITLE = "Enviar a mi biblioteca"
ICON = Path(__file__).with_name("icono.ico")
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
        work_area: Callable[[], tuple[int, int, int, int] | None] = screen.work_area,
        chrome: Callable[[tk.Misc], int] = screen.window_chrome,
        scale: float | None = None,
    ) -> None:
        self.root, self.c = root, controller
        self._work_area, self._chrome = work_area, chrome
        # Medidas en píxeles según la escala de Windows (125 %, 150 %…); las letras ya se escalan solas.
        self.scale = scale if scale is not None else screen.ui_scale(root.winfo_fpixels("1i"))
        self.wrap = self._px(WRAP)
        self._ask_file, self._confirm = ask_file, confirm
        self._show_info, self._show_error = show_info, show_error
        # Sin consola: un error en la ventana se dice con palabras y queda en el registro local.
        root.report_callback_exception = self._on_tk_error
        self._closing = False
        root.title(TITLE)
        if ICON.is_file():
            try:
                root.iconbitmap(default=str(ICON))
            except tk.TclError:  # un icono que no se puede leer no impide abrir el programa
                pass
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

        self.login_frame = ttk.Frame(root, padding=self._px(24))
        self.send_frame = ttk.Frame(root, padding=(self._px(24), self._px(18), self._px(24), self._px(14)))
        self._build_login()
        self._build_send()
        if self.c.start() == Screen.SEND:
            self.show_send()
        else:
            self.show_login()
        self._fit_to_screen()
        if poll:
            root.after(POLL_MS, self._poll)

    def _px(self, pixels: int) -> int:
        return round(pixels * self.scale)

    def _show_message(self, label: ttk.Label, message: tk.StringVar) -> None:
        """Un renglón de mensaje solo ocupa sitio si hay mensaje; la altura de la ventana lo sigue."""
        if message.get():
            label.grid()
        else:
            label.grid_remove()
        self._schedule_refit()

    def _fit_to_screen(self) -> None:
        """Abre la ventana como mucho de la altura útil de la pantalla; lo que no cabe de la ficha se desplaza."""
        self.root.update_idletasks()
        width = max(self.login_frame.winfo_reqwidth(), self.send_frame.winfo_reqwidth(), self._px(560))
        natural = self._current_frame().winfo_reqheight()
        work = self._work_area()
        if work is None:
            height = natural
            self.root.geometry(f"{width}x{height}")
        else:
            chrome = self._chrome(self.root)
            left, top, right, bottom = work
            width = min(width, right - left)
            height = screen.fitted_height(natural, work_height=bottom - top, chrome=chrome)
            x, y = screen.placement(width, height, chrome=chrome, work=work)
            self.root.geometry(f"{width}x{height}+{x}+{y}")
        self.root.minsize(min(width, self._px(480)), min(height, screen.MIN_HEIGHT))
        self._fitted = True

    def _current_frame(self) -> ttk.Frame:
        return self.send_frame if self.send_frame.winfo_manager() else self.login_frame

    def _schedule_refit(self) -> None:
        """Ajusta la altura cuando Tk termine de colocar lo que cambió (una sola vez por tanda de cambios)."""
        if getattr(self, "_fitted", False) and not getattr(self, "_refit_pending", False):
            self._refit_pending = True
            self.root.after_idle(self._refit)

    def _refit(self) -> None:
        """La altura sigue a lo que se ve: crece si aparece un recuadro (envío sin terminar, avance, resultado o
        error) y se achica al cambiar de vista (Entrar ↔ programa) o cuando un recuadro desaparece. Nunca pasa
        de la altura útil ni se sale por abajo. Durante un envío en curso no se achica: que no salte bajo el
        ratón mientras se mira el avance. Visto en el Sandbox: con «Envío sin terminar» la ficha quedaba casi
        sin sitio, y al irse el recuadro o al cerrar sesión quedaba un hueco vacío."""
        self._refit_pending = False
        self.root.update_idletasks()
        match = re.fullmatch(r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)", self.root.geometry())
        if match is None:
            return
        width, current, x, y = (int(v) for v in match.groups())
        natural = self._current_frame().winfo_reqheight()
        work = self._work_area()
        if work is None:
            height = natural
        else:
            chrome = self._chrome(self.root)
            top, bottom = work[1], work[3]
            height = screen.fitted_height(natural, work_height=bottom - top, chrome=chrome)
            if y + height + chrome > bottom:
                y = max(top, bottom - height - chrome)
        if height < current and self.c.sending:
            return
        if height != current:
            self.root.geometry(f"{width}x{height}+{x}+{y}")

    # --- Pantalla «Entrar» ---------------------------------------------------------------------------

    def _build_login(self) -> None:
        f = self.login_frame
        ttk.Label(f, text="Entrar", style="Heading.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(f, text="Usa el mismo usuario y contraseña de la página web.", wraplength=self.wrap).grid(
            row=1, column=0, sticky="w", pady=(self._px(4), self._px(16)))
        ttk.Label(f, text="Usuario").grid(row=2, column=0, sticky="w")
        self.username_var = tk.StringVar(master=self.root)
        self.username_entry = ttk.Entry(f, textvariable=self.username_var, width=40)
        self.username_entry.grid(row=3, column=0, sticky="we", pady=(self._px(2), self._px(10)))
        ttk.Label(f, text="Contraseña").grid(row=4, column=0, sticky="w")
        self.password_var = tk.StringVar(master=self.root)
        self.password_entry = ttk.Entry(f, textvariable=self.password_var, show="•", width=40)
        self.password_entry.grid(row=5, column=0, sticky="we", pady=(self._px(2), self._px(14)))
        self.login_button = ttk.Button(f, text="Entrar", command=self.on_login)
        self.login_button.grid(row=6, column=0, sticky="w")
        self.login_message = tk.StringVar(master=self.root)
        self.login_label = ttk.Label(f, textvariable=self.login_message, wraplength=self.wrap)
        self.login_label.grid(row=7, column=0, sticky="w", pady=(self._px(14), 0))
        self.login_label.grid_remove()  # sin mensaje no ocupa un renglón vacío (visto en el Sandbox)
        self.login_message.trace_add("write", lambda *_: self._show_message(self.login_label, self.login_message))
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
        self._schedule_refit()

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
        """Arriba, fijo: sesión, envío sin terminar y «Elegir PDF…». En medio, con desplazamiento si no cabe:
        la ficha. Abajo, fijo y siempre a la vista: «Enviar», el mensaje de error, el avance y el resultado."""
        px, f = self._px, self.send_frame
        f.columnconfigure(0, weight=1)
        f.rowconfigure(1, weight=1)

        head = ttk.Frame(f)
        head.grid(row=0, column=0, sticky="we")
        head.columnconfigure(1, weight=1)
        top = ttk.Frame(head)
        top.grid(row=0, column=0, columnspan=2, sticky="we")
        top.columnconfigure(0, weight=1)
        self.session_var = tk.StringVar(master=self.root)
        ttk.Label(top, textvariable=self.session_var, wraplength=px(360)).grid(row=0, column=0, sticky="w")
        self.logout_button = ttk.Button(top, text="Cerrar sesión en este PC", command=self.on_logout)
        self.logout_button.grid(row=0, column=1, sticky="e")

        self.pending_box = ttk.LabelFrame(head, text="Envío sin terminar", padding=px(10))
        self.pending_var = tk.StringVar(master=self.root)
        ttk.Label(self.pending_box, textvariable=self.pending_var, wraplength=self.wrap).grid(
            row=0, column=0, columnspan=2, sticky="w")
        self.resume_button = ttk.Button(self.pending_box, text="Continuar", command=self.on_resume)
        self.resume_button.grid(row=1, column=0, sticky="w", pady=(px(8), 0))
        self.discard_button = ttk.Button(self.pending_box, text="Descartar", command=self.on_discard)
        self.discard_button.grid(row=1, column=1, sticky="w", padx=(px(8), 0), pady=(px(8), 0))

        ttk.Label(head, text="Enviar un documento", style="Heading.TLabel").grid(
            row=2, column=0, columnspan=2, sticky="w", pady=(px(14), px(8)))
        self.pdf_path = ""
        self.choose_button = ttk.Button(head, text="Elegir PDF…", command=self.on_choose)
        self.choose_button.grid(row=3, column=0, sticky="w")
        self.file_var = tk.StringVar(master=self.root, value="Ningún archivo elegido.")
        ttk.Label(head, textvariable=self.file_var, wraplength=px(380)).grid(row=3, column=1, sticky="w",
                                                                             padx=(px(10), 0))  # fmt: skip
        ttk.Label(head, text="Ficha (opcional; la puedes completar después en la página web):",
                  wraplength=self.wrap).grid(row=4, column=0, columnspan=2, sticky="w", pady=(px(12), px(4)))  # fmt: skip

        background = ttk.Style(self.root).lookup("TFrame", "background") or "SystemButtonFace"
        self.sheet = ScrollArea(f, background=background)
        self.sheet.grid(row=1, column=0, sticky="nsew")
        g = self.sheet.inner
        g.columnconfigure(1, weight=1)
        self.field_vars: dict[str, tk.StringVar] = {}
        self.field_entries: dict[str, ttk.Entry] = {}
        row = 0
        for name, label, _limit in FIELDS:
            ttk.Label(g, text=label).grid(row=row, column=0, sticky="w", pady=px(3))
            var = tk.StringVar(master=self.root)
            entry = ttk.Entry(g, textvariable=var)
            entry.grid(row=row, column=1, columnspan=2, sticky="we", padx=(px(10), px(4)), pady=px(3))
            self.field_vars[name], self.field_entries[name] = var, entry
            row += 1
        ttk.Label(g, text="DOC_ID en tu matriz").grid(row=row, column=0, sticky="w", pady=px(3))
        self.doc_id_var = tk.StringVar(master=self.root)
        self.doc_id_entry = ttk.Entry(g, textvariable=self.doc_id_var, width=12)
        self.doc_id_entry.grid(row=row, column=1, sticky="w", padx=(px(10), 0), pady=px(3))
        ttk.Label(g, text="Solo si el documento ya está en la hoja 01 (p. ej., DOC-012). Si no, el sistema le da uno.",
                  wraplength=self.wrap).grid(row=row + 1, column=0, columnspan=3, sticky="w", pady=(0, px(4)))  # fmt: skip
        for entry in (*self.field_entries.values(), self.doc_id_entry):  # con Tab, el campo se pone a la vista
            entry.bind("<FocusIn>", lambda e: self.sheet.see(e.widget), add="+")

        self.footer = ttk.Frame(f)
        self.footer.grid(row=2, column=0, sticky="we")
        self.footer.columnconfigure(0, weight=1)
        ttk.Separator(self.footer).grid(row=0, column=0, sticky="we", pady=(px(6), px(10)))
        self.send_button = ttk.Button(self.footer, text="Enviar", command=self.on_send)
        self.send_button.grid(row=1, column=0, sticky="w")
        self.form_message = tk.StringVar(master=self.root)
        self.form_label = ttk.Label(self.footer, textvariable=self.form_message, style="Error.TLabel",
                                    wraplength=self.wrap)  # fmt: skip
        self.form_label.grid(row=2, column=0, sticky="w", pady=(px(6), 0))
        self.form_label.grid_remove()  # sin error no ocupa un renglón vacío
        self.form_message.trace_add("write", lambda *_: self._show_message(self.form_label, self.form_message))

        self.progress_box = ttk.Frame(self.footer)
        self.progress_box.columnconfigure(0, weight=1)
        self.status_var = tk.StringVar(master=self.root)
        ttk.Label(self.progress_box, textvariable=self.status_var, wraplength=self.wrap).grid(
            row=0, column=0, columnspan=2, sticky="w")
        self.progress = ttk.Progressbar(self.progress_box, mode="determinate", maximum=100)
        self.progress.grid(row=1, column=0, sticky="we", pady=(px(6), 0))
        self.cancel_button = ttk.Button(self.progress_box, text="Cancelar", command=self.on_cancel)
        self.cancel_button.grid(row=1, column=1, sticky="e", padx=(px(10), 0), pady=(px(6), 0))

        self.result_box = ttk.Frame(self.footer)
        self.result_var = tk.StringVar(master=self.root)
        self.result_label = ttk.Label(self.result_box, textvariable=self.result_var, wraplength=self.wrap,
                                      style="Ok.TLabel")  # fmt: skip
        self.result_label.grid(row=0, column=0, sticky="w")
        self.another_button = ttk.Button(self.result_box, text="Enviar otro", command=self.on_another)
        self.another_button.grid(row=1, column=0, sticky="w", pady=(px(10), 0))
        self._feedback_row = 3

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
        self._schedule_refit()

    def _refresh_pending(self) -> None:
        item = self.c.pending_item
        if item is None:
            self.pending_box.grid_forget()
            self._schedule_refit()
            return
        self.pending_var.set(f"Hay un envío sin terminar de «{Path(item.pdf_path).name}». «Continuar» sigue donde quedó; "
                             "«Descartar» borra lo ya procesado.")  # fmt: skip
        self.pending_box.grid(row=1, column=0, columnspan=2, sticky="we", pady=(self._px(12), 0))
        self._schedule_refit()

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
            self._go_to_field(exc.field)
            return
        self.form_message.set("")
        self.result_box.grid_forget()
        self._schedule_refit()
        self._set_form_enabled(False)
        self.status_var.set("Empezando…")
        self.progress.configure(value=0)
        self.progress_box.grid(row=self._feedback_row, column=0, sticky="we", pady=(self._px(8), 0))
        self._schedule_refit()
        self.cancel_button.state(["!disabled"])
        self.cancel_button.focus_set()

    def _go_to_field(self, field: str | None) -> None:
        """Lleva la vista y el foco al campo con el error (la ficha puede estar desplazada)."""
        target = {"pdf": self.choose_button, "doc_id": self.doc_id_entry, **self.field_entries}.get(field or "")
        if target is None:
            return
        target.focus_set()
        if target is not self.choose_button:
            self.sheet.see(target)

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
        self._schedule_refit()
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
        self._schedule_refit()
        self._set_form_enabled(True)
        self._refresh_pending()

    def _on_sent(self, result: SendResult) -> None:
        self._finish()
        lines = [result.message or ""]
        lines += [f"Aviso: {w}" for w in result.warnings]
        self.result_var.set("\n".join(lines))
        self.result_label.configure(style="Ok.TLabel")
        self.result_box.grid(row=self._feedback_row, column=0, sticky="we", pady=(self._px(8), 0))
        self._schedule_refit()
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
