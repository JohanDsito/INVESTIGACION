"""Zona con desplazamiento vertical para la ficha de la ventana (CLAUDE.md §20, tarea 6)."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk


class ScrollArea(ttk.Frame):
    """Zona con barra de desplazamiento vertical que solo aparece si el contenido no cabe.

    El contenido va en ``inner``. La rueda del ratón desplaza mientras el puntero está encima; ``see``
    pone un widget a la vista (al llegar con Tab o al señalar un error).
    """

    MARGIN = 6

    def __init__(self, master: tk.Misc, *, background: str) -> None:
        super().__init__(master)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(self, highlightthickness=0, borderwidth=0, background=background, height=1)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.inner = ttk.Frame(self.canvas)
        self._window = self.canvas.create_window(0, 0, window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", self._on_inner, add="+")
        self.canvas.bind("<Configure>", self._on_canvas, add="+")
        self.canvas.bind("<Enter>", lambda _e: self.canvas.bind_all("<MouseWheel>", self._on_wheel), add="+")
        self.canvas.bind("<Leave>", lambda _e: self.canvas.unbind_all("<MouseWheel>"), add="+")

    def _on_inner(self, _event=None) -> None:
        # La altura pedida es la del contenido: así la ventana sabe su tamaño natural.
        self.canvas.configure(scrollregion=(0, 0, self.inner.winfo_reqwidth(), self.inner.winfo_reqheight()),
                              height=self.inner.winfo_reqheight())  # fmt: skip
        self._toggle()

    def _on_canvas(self, event) -> None:
        self.canvas.itemconfigure(self._window, width=event.width)
        self._toggle()

    def scrollable(self) -> bool:
        """¿El contenido es más alto que la zona visible?"""
        return self.inner.winfo_reqheight() > self.canvas.winfo_height() + 1

    def _toggle(self) -> None:
        if self.scrollable():
            self.scrollbar.grid(row=0, column=1, sticky="ns")
        else:
            self.scrollbar.grid_remove()
            self.canvas.yview_moveto(0)

    def _on_wheel(self, event) -> None:
        if self.scrollable():
            self.canvas.yview_scroll(int(-event.delta / 120) or (-1 if event.delta > 0 else 1), "units")

    def see(self, widget: tk.Misc) -> None:
        """Desplaza lo justo para que ``widget`` (dentro de ``inner``) quede entero a la vista."""
        self.update_idletasks()
        if not self.scrollable():
            return
        total = max(1, self.inner.winfo_reqheight())
        y = widget.winfo_rooty() - self.inner.winfo_rooty()
        height, view = widget.winfo_height(), self.canvas.winfo_height()
        top = self.canvas.canvasy(0)
        if y - self.MARGIN < top:
            self.canvas.yview_moveto(max(0, y - self.MARGIN) / total)
        elif y + height + self.MARGIN > top + view:
            self.canvas.yview_moveto(min(total - view, y + height + self.MARGIN - view) / total)
