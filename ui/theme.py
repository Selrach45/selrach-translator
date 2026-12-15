from __future__ import annotations

import ctypes
import tkinter as tk
from pathlib import Path
from tkinter import ttk

WINDOW_GEOMETRY = "1180x760"
WINDOW_MIN_SIZE = (980, 640)
ICONE = Path(__file__).resolve().parent.parent / "assets" / "icone.ico"

FONT_FAMILY = "Segoe UI Variable Text"
FONT_DISPLAY = "Segoe UI Variable Display"
FONT_ICONS = "Segoe Fluent Icons"

BG = "#0e1014"
SIDEBAR = "#12151a"
PANEL = "#161a20"
PANEL_SOFT = "#1f242c"
CARD = "#171b21"
FIELD = "#0f1216"
BORDER = "#272d36"
BORDER_SOFT = "#20252d"
ACCENT = "#8b7cff"
ACCENT_2 = "#5ee0c0"
ACCENT_DARK = "#6c5ce7"
ACCENT_HOVER = "#7d6ef2"
TEXT = "#eef1f5"
TEXT_SOFT = "#c3c9d2"
MUTED = "#8a93a0"
DIM = "#5d6673"
SUCCESS = "#4ade80"
WARNING = "#fbbf24"
DANGER = "#f87171"
DANGER_BG = "#3a1f24"
DANGER_HOVER = "#4a262c"

RADIUS = 14

PAGINAS = ["Início", "Visual Novel", "Jogos (tela)", "Voz", "Texto", "Configurações"]
ICONES = {
    "Início": "",
    "Visual Novel": "",
    "Jogos (tela)": "",
    "Voz": "",
    "Texto": "",
    "Configurações": "",
}

IDIOMAS = {
    "Inglês": "en",
    "Japonês": "ja",
    "Tailandês": "th",
}


def nome_idioma(codigo: str, padrao: str = "Inglês") -> str:
    for nome, c in IDIOMAS.items():
        if c == codigo:
            return nome
    return padrao


def janela_escura(janela: tk.Misc) -> None:
    try:
        janela.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(janela.winfo_id()) or janela.winfo_id()
        dwm = ctypes.windll.dwmapi
        sim = ctypes.c_int(1)
        dwm.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(sim), ctypes.sizeof(sim))
        cantos = ctypes.c_int(2)
        dwm.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(cantos), ctypes.sizeof(cantos))
        cor = ctypes.c_int(int(BG[5:7] + BG[3:5] + BG[1:3], 16))
        dwm.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(cor), ctypes.sizeof(cor))
    except Exception:
        pass
    if ICONE.exists():
        try:
            janela.iconbitmap(default=str(ICONE)) if isinstance(janela, tk.Tk) else janela.iconbitmap(str(ICONE))
        except tk.TclError:
            pass


def apply_theme(root: tk.Tk) -> None:
    try:
        # ícone próprio na barra de tarefas em vez do ícone do Python
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("SelrachTranslator")
    except Exception:
        pass
    root.title("Selrach Translator")
    root.geometry(WINDOW_GEOMETRY)
    root.minsize(*WINDOW_MIN_SIZE)
    root.configure(bg=BG)
    janela_escura(root)

    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass

    style.configure(
        "Glass.TCombobox",
        fieldbackground=FIELD, background=PANEL_SOFT, foreground=TEXT, arrowcolor=TEXT_SOFT, bordercolor=BORDER,
        lightcolor=FIELD, darkcolor=FIELD, insertcolor=TEXT, padding=(10, 7), arrowsize=14,
    )
    style.map(
        "Glass.TCombobox",
        fieldbackground=[("readonly", FIELD)],
        foreground=[("readonly", TEXT)],
        selectbackground=[("readonly", FIELD)],
        selectforeground=[("readonly", TEXT)],
        bordercolor=[("focus", ACCENT), ("hover", "#3a4250")],
        arrowcolor=[("hover", TEXT)],
        background=[("readonly", FIELD), ("active", PANEL_SOFT), ("pressed", PANEL_SOFT)],
        lightcolor=[("focus", ACCENT)],
        darkcolor=[("focus", ACCENT)],
    )
    root.option_add("*TCombobox*Listbox.background", PANEL)
    root.option_add("*TCombobox*Listbox.foreground", TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", ACCENT_DARK)
    root.option_add("*TCombobox*Listbox.selectForeground", TEXT)
    root.option_add("*TCombobox*Listbox.font", (FONT_FAMILY, 10))
    root.option_add("*TCombobox*Listbox.borderWidth", 0)

    style.configure(
        "Glass.Vertical.TScrollbar",
        gripcount=0, background=PANEL_SOFT, darkcolor=PANEL_SOFT, lightcolor=PANEL_SOFT, troughcolor=BG,
        bordercolor=BG, arrowcolor=BG, relief="flat", width=10,
    )
    style.map("Glass.Vertical.TScrollbar", background=[("active", "#3a4250")])
    style.layout("Glass.Vertical.TScrollbar", [("Vertical.Scrollbar.trough", {"children": [("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})], "sticky": "ns"})])

    style.configure("Glass.Treeview", background=FIELD, fieldbackground=FIELD, foreground=TEXT, bordercolor=BORDER,
                    lightcolor=FIELD, darkcolor=FIELD, rowheight=28, font=(FONT_FAMILY, 10))
    style.map("Glass.Treeview", background=[("selected", ACCENT_DARK)], foreground=[("selected", TEXT)])
    style.configure("Glass.Treeview.Heading", background=PANEL_SOFT, foreground=TEXT_SOFT, relief="flat",
                    bordercolor=BORDER, font=(FONT_FAMILY, 9, "bold"), padding=(8, 6))
    style.map("Glass.Treeview.Heading", background=[("active", PANEL_SOFT)])
