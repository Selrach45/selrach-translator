from __future__ import annotations

import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk
from typing import Callable

from . import theme


def font(size: int, weight: str = "normal", display: bool = False) -> tuple[str, int, str]:
    return (theme.FONT_DISPLAY if display else theme.FONT_FAMILY, size, weight)


def _bg_de(widget: tk.Widget, padrao: str = theme.BG) -> str:
    try:
        return widget.cget("bg")
    except Exception:
        return padrao


def _retangulo_arredondado(c: tk.Canvas, x1, y1, x2, y2, r, **kw):
    r = max(0, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
    pts = [
        x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
        x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1,
    ]
    return c.create_polygon(pts, smooth=True, splinesteps=24, **kw)


class ScrollableFrame(tk.Frame):
    def __init__(self, parent: tk.Widget):
        super().__init__(parent, bg=theme.BG)
        self.canvas = tk.Canvas(self, bg=theme.BG, highlightthickness=0, bd=0)
        self.scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview, style="Glass.Vertical.TScrollbar")
        self.content = tk.Frame(self.canvas, bg=theme.BG)
        self.window_id = self.canvas.create_window((0, 0), window=self.content, anchor="nw")
        self.canvas.configure(yscrollcommand=self.scrollbar.set)

        self.canvas.pack(side="left", fill="both", expand=True)
        self.scrollbar.pack(side="right", fill="y", padx=(0, 4), pady=6)

        self._mouse_inside = False
        self.content.bind("<Configure>", self._on_content_configure)
        self.canvas.bind("<Configure>", self._on_canvas_configure)
        for w in (self.canvas, self.content):
            w.bind("<Enter>", self._activate_scroll)
            w.bind("<Leave>", self._deactivate_scroll)
        self.canvas.bind_all("<MouseWheel>", self._on_mousewheel, add="+")

    def _on_content_configure(self, _event=None) -> None:
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_canvas_configure(self, event) -> None:
        self.canvas.itemconfigure(self.window_id, width=event.width)

    def _activate_scroll(self, _event=None) -> None:
        self._mouse_inside = True

    def _deactivate_scroll(self, _event=None) -> None:
        self._mouse_inside = False

    def _on_mousewheel(self, event) -> None:
        if self._mouse_inside and self.winfo_ismapped():
            self.canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")


class GlassCard(tk.Canvas):

    def __init__(self, parent: tk.Widget, title: str | None = None, subtitle: str | None = None, compact: bool = False, icone: str | None = None):
        self._pad = 14 if compact else 20
        super().__init__(parent, bg=_bg_de(parent), highlightthickness=0, bd=0, height=60)
        self._forma = None
        self.inner = tk.Frame(self, bg=theme.CARD)
        self._win = self.create_window(self._pad, self._pad, window=self.inner, anchor="nw")
        if title:
            topo = tk.Frame(self.inner, bg=theme.CARD)
            topo.pack(fill="x")
            if icone:
                tk.Label(topo, text=icone, bg=theme.CARD, fg=theme.ACCENT, font=(theme.FONT_ICONS, 14)).pack(side="left", padx=(0, 10))
            tk.Label(topo, text=title, bg=theme.CARD, fg=theme.TEXT, font=font(13, "bold", display=True)).pack(side="left")
        if subtitle:
            self._sub = tk.Label(self.inner, text=subtitle, bg=theme.CARD, fg=theme.MUTED, font=font(9), wraplength=680, justify="left")
            self._sub.pack(anchor="w", pady=(4, 0))
        self.inner.bind("<Configure>", self._ajustar_altura)
        self.bind("<Configure>", self._redesenhar)

    def _ajustar_altura(self, _e=None) -> None:
        h = self.inner.winfo_reqheight() + 2 * self._pad
        if int(self.cget("height")) != h:
            self.configure(height=h)

    def _redesenhar(self, e) -> None:
        w, h = e.width, e.height
        self.itemconfigure(self._win, width=max(10, w - 2 * self._pad))
        if self._forma:
            self.delete(self._forma)
        self._forma = _retangulo_arredondado(self, 1, 1, w - 1, h - 1, theme.RADIUS, fill=theme.CARD, outline=theme.BORDER_SOFT)
        self.tag_lower(self._forma)
        if hasattr(self, "_sub"):
            self._sub.configure(wraplength=max(200, w - 2 * self._pad - 10))


def page_header(parent: tk.Widget, title: str, subtitle: str = "") -> tk.Frame:
    frame = tk.Frame(parent, bg=theme.BG)
    frame.pack(fill="x", padx=28, pady=(26, 16))
    tk.Label(frame, text=title, bg=theme.BG, fg=theme.TEXT, font=font(24, "bold", display=True)).pack(anchor="w")
    if subtitle:
        tk.Label(frame, text=subtitle, bg=theme.BG, fg=theme.MUTED, font=font(10), wraplength=760, justify="left").pack(anchor="w", pady=(4, 0))
    return frame


class PillButton(tk.Canvas):
    def __init__(self, parent: tk.Widget, text: str, command: Callable | None, cor: str, cor_hover: str, cor_texto: str = theme.TEXT, icone: str | None = None, altura: int = 40):
        self._fonte = tkfont.Font(family=theme.FONT_FAMILY, size=10, weight="bold")
        self._texto = text
        self._icone = icone
        largura = self._fonte.measure(text) + 36 + (24 if icone else 0)
        super().__init__(parent, bg=_bg_de(parent), highlightthickness=0, bd=0, height=altura, width=largura, cursor="hand2")
        self._cmd = command
        self._cor, self._hover, self._cor_texto = cor, cor_hover, cor_texto
        self._ativo = True
        self.bind("<Configure>", lambda _e: self._desenhar())
        self.bind("<Enter>", lambda _e: self._desenhar(hover=True))
        self.bind("<Leave>", lambda _e: self._desenhar())
        self.bind("<ButtonRelease-1>", self._clique)

    def _desenhar(self, hover: bool = False) -> None:
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w < 4:
            return
        cor = self._hover if hover and self._ativo else self._cor
        _retangulo_arredondado(self, 0, 0, w, h, 10, fill=cor, outline=cor)
        cor_txt = self._cor_texto if self._ativo else theme.DIM
        if self._icone:
            larg_txt = self._fonte.measure(self._texto)
            x0 = w / 2 - (larg_txt + 24) / 2
            self.create_text(x0 + 8, h / 2, text=self._icone, fill=cor_txt, font=(theme.FONT_ICONS, 11))
            self.create_text(x0 + 24 + larg_txt / 2, h / 2, text=self._texto, fill=cor_txt, font=self._fonte)
        else:
            self.create_text(w / 2, h / 2, text=self._texto, fill=cor_txt, font=self._fonte)

    def _clique(self, e) -> None:
        if self._ativo and self._cmd and 0 <= e.x <= self.winfo_width() and 0 <= e.y <= self.winfo_height():
            self._cmd()

    def configure(self, cnf=None, **kw):
        mudou = False
        if "text" in kw:
            self._texto = kw.pop("text")
            mudou = True
        if "command" in kw:
            self._cmd = kw.pop("command")
        if "state" in kw:
            self._ativo = kw.pop("state") != "disabled"
            mudou = True
        if "cor" in kw:
            self._cor = kw.pop("cor")
            self._hover = kw.pop("cor_hover", self._cor)
            mudou = True
        r = super().configure(cnf, **kw) if (cnf or kw) else None
        if mudou:
            self._desenhar()
        return r

    config = configure


def primary_button(parent: tk.Widget, text: str, command: Callable, accent: str = theme.ACCENT_DARK, icone: str | None = None) -> PillButton:
    hover = theme.ACCENT_HOVER if accent == theme.ACCENT_DARK else accent
    return PillButton(parent, text, command, accent, hover, icone=icone)


def secondary_button(parent: tk.Widget, text: str, command: Callable, icone: str | None = None) -> PillButton:
    return PillButton(parent, text, command, theme.PANEL_SOFT, "#2a313b", theme.TEXT_SOFT, icone=icone)


class NavButton(tk.Frame):
    def __init__(self, parent: tk.Widget, text: str, command: Callable):
        super().__init__(parent, bg=theme.SIDEBAR, cursor="hand2")
        self._ativo = False
        self.barra = tk.Frame(self, bg=theme.SIDEBAR, width=3)
        self.barra.pack(side="left", fill="y", pady=8)
        self.icone = tk.Label(self, text=theme.ICONES.get(text, ""), bg=theme.SIDEBAR, fg=theme.MUTED, font=(theme.FONT_ICONS, 13), width=2)
        self.icone.pack(side="left", padx=(12, 8), pady=10)
        self.rotulo = tk.Label(self, text=text, bg=theme.SIDEBAR, fg=theme.TEXT_SOFT, font=font(10), anchor="w")
        self.rotulo.pack(side="left", fill="x", expand=True)
        for w in (self, self.icone, self.rotulo):
            w.bind("<Button-1>", lambda _e: command())
            w.bind("<Enter>", lambda _e: self._pintar(True))
            w.bind("<Leave>", lambda _e: self._pintar(False))

    def _pintar(self, hover: bool) -> None:
        bg = theme.PANEL_SOFT if self._ativo else ("#181c22" if hover else theme.SIDEBAR)
        for w in (self, self.icone, self.rotulo):
            w.configure(bg=bg)
        self.barra.configure(bg=theme.ACCENT if self._ativo else bg)
        self.icone.configure(fg=theme.ACCENT if self._ativo else theme.MUTED)
        self.rotulo.configure(fg=theme.TEXT if self._ativo else theme.TEXT_SOFT, font=font(10, "bold" if self._ativo else "normal"))

    def definir_ativo(self, ativo: bool) -> None:
        self._ativo = ativo
        self._pintar(False)


def field_label(parent: tk.Widget, text: str, bg: str = theme.CARD) -> tk.Label:
    label = tk.Label(parent, text=text, bg=bg, fg=theme.TEXT_SOFT, font=font(9, "bold"))
    label.pack(anchor="w", pady=(12, 5))
    return label


def hint(parent: tk.Widget, text: str, bg: str = theme.CARD) -> tk.Label:
    lb = tk.Label(parent, text=text, bg=bg, fg=theme.MUTED, font=font(9), justify="left", anchor="w", wraplength=640)
    lb.pack(fill="x", pady=(4, 0))
    return lb


def combo(parent: tk.Widget, variable: tk.StringVar | None = None, values: list[str] | tuple[str, ...] = ()) -> ttk.Combobox:
    box = ttk.Combobox(parent, values=list(values), textvariable=variable, state="readonly", style="Glass.TCombobox", font=font(10))
    box.pack(fill="x")
    return box


def entry(parent: tk.Widget, variable: tk.StringVar, width: int = 12) -> tk.Entry:
    e = tk.Entry(
        parent,
        textvariable=variable,
        width=width,
        bg=theme.FIELD,
        fg=theme.TEXT,
        insertbackground=theme.TEXT,
        relief="flat",
        bd=0,
        font=font(10),
        highlightthickness=1,
        highlightbackground=theme.BORDER,
        highlightcolor=theme.ACCENT,
    )
    e.pack(fill="x", ipady=8, ipadx=6)
    return e


def check(parent: tk.Widget, text: str, variable: tk.BooleanVar, bg: str = theme.CARD) -> tk.Checkbutton:
    c = tk.Checkbutton(
        parent,
        text="  " + text,
        variable=variable,
        bg=bg,
        fg=theme.TEXT_SOFT,
        selectcolor=theme.FIELD,
        activebackground=bg,
        activeforeground=theme.TEXT,
        font=font(10),
        anchor="w",
        bd=0,
        highlightthickness=0,
        cursor="hand2",
    )
    c.pack(fill="x", pady=(6, 0))
    return c


def text_box(parent: tk.Widget, height: int) -> tk.Text:
    box = tk.Text(
        parent,
        height=height,
        bg=theme.FIELD,
        fg=theme.TEXT,
        insertbackground=theme.TEXT,
        relief="flat",
        bd=0,
        font=font(10),
        wrap="word",
        padx=14,
        pady=12,
        highlightthickness=1,
        highlightbackground=theme.BORDER,
        highlightcolor=theme.ACCENT,
    )
    box.pack(fill="both", expand=True)
    return box


class LevelMeter(tk.Canvas):
    def __init__(self, parent: tk.Widget, cor: str = theme.ACCENT_2):
        super().__init__(parent, bg=_bg_de(parent), highlightthickness=0, bd=0, height=8)
        self._cor = cor
        self._v = 0.0

    def definir(self, valor: float) -> None:
        self._v = max(0.0, min(1.0, valor))
        w, h = self.winfo_width(), self.winfo_height()
        self.delete("all")
        _retangulo_arredondado(self, 0, 0, w, h, 4, fill=theme.FIELD, outline=theme.FIELD)
        if self._v > 0.01:
            _retangulo_arredondado(self, 0, 0, max(8, w * self._v), h, 4, fill=self._cor, outline=self._cor)


class CollapsibleSection(tk.Frame):
    def __init__(self, parent: tk.Widget, title: str, start_open: bool = False):
        super().__init__(parent, bg=theme.CARD)
        self.title = title
        self.open_var = tk.BooleanVar(value=start_open)
        self.header = tk.Label(self, text=self._rotulo(start_open), anchor="w", bg=theme.CARD, fg=theme.ACCENT, font=font(10, "bold"), cursor="hand2")
        self.header.pack(fill="x", pady=(12, 4))
        self.header.bind("<Button-1>", lambda _e: self.toggle())
        self.body = tk.Frame(self, bg=theme.CARD)
        if start_open:
            self.body.pack(fill="x")

    def _rotulo(self, aberto: bool) -> str:
        return ("▾  " if aberto else "▸  ") + self.title

    def toggle(self) -> None:
        is_open = not self.open_var.get()
        self.open_var.set(is_open)
        self.header.configure(text=self._rotulo(is_open))
        if is_open:
            self.body.pack(fill="x")
        else:
            self.body.pack_forget()
