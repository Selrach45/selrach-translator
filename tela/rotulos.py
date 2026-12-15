from __future__ import annotations

import ctypes
import tkinter as tk
import tkinter.font as tkfont

from tela.menus import Rotulo

CHAVE = "#010203"  # cor que vira transparente
GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
WDA_EXCLUDEFROMCAPTURE = 0x11


class CamadaRotulos:
    def __init__(self, master: tk.Misc, opacidade: float = 1.0):  # opaco: o japonês não vaza por baixo
        self.janela = tk.Toplevel(master)
        self.janela.overrideredirect(True)
        self.janela.attributes("-topmost", True)
        self.janela.configure(bg=CHAVE)
        try:
            self.janela.attributes("-transparentcolor", CHAVE)
            self.janela.attributes("-alpha", opacidade)
        except tk.TclError:
            pass
        self.canvas = tk.Canvas(self.janela, bg=CHAVE, highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)
        self.janela.withdraw()
        self._configurado = False

    def _configurar_janela(self) -> None:
        if self._configurado:
            return
        self.janela.update_idletasks()
        u = ctypes.windll.user32
        hwnd = u.GetAncestor(self.janela.winfo_id(), 2) or self.janela.winfo_id()
        estilo = u.GetWindowLongW(hwnd, GWL_EXSTYLE)
        u.SetWindowLongW(hwnd, GWL_EXSTYLE, estilo | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE)
        u.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE)
        self._configurado = True

    @property
    def visivel(self) -> bool:
        return self.janela.winfo_viewable()

    def mostrar(self, rect: tuple[int, int, int, int], rotulos: list[Rotulo]) -> None:
        l, t, r, b = rect
        self.janela.geometry(f"{r - l}x{b - t}+{l}+{t}")
        self.janela.deiconify()
        self._configurar_janela()
        self.canvas.delete("all")
        for ro in rotulos:
            if not ro.traducao:
                continue
            self._desenhar(ro, l, t, r - l)

    def _desenhar(self, ro: Rotulo, ox: int, oy: int, largura_tela: int) -> None:
        x1, y1, x2, y2 = ro.x1 - ox, ro.y1 - oy, ro.x2 - ox, ro.y2 - oy
        h = max(12, y2 - y1)
        tamanho = max(11, min(28, int(h * 0.66)))
        fonte = tkfont.Font(family="Segoe UI Variable Text", size=-tamanho, weight="bold")
        largura = fonte.measure(ro.traducao)
        # Tradução maior que o original: diminui a fonte até caber, depois deixa passar para a direita.
        # Menus costumam ter espaço livre à direita: só encolhe se passar muito do tamanho do original.
        while largura > (x2 - x1) * 2.2 and tamanho > 11:
            tamanho -= 1
            fonte = tkfont.Font(family="Segoe UI Variable Text", size=-tamanho, weight="bold")
            largura = fonte.measure(ro.traducao)
        pad = 4
        bx2 = min(largura_tela - 2, max(x2, x1 + largura + 2 * pad))
        self.canvas.create_rectangle(x1 - pad, y1 - 3, bx2, y2 + 3, fill="#0b0f17", outline="#8b7cff", width=1)
        self.canvas.create_text(x1, (y1 + y2) / 2, text=ro.traducao, anchor="w", fill="#ffffff", font=fonte, width=max(40, bx2 - x1))

    def esconder(self) -> None:
        self.canvas.delete("all")
        self.janela.withdraw()

    def destruir(self) -> None:
        try:
            self.janela.destroy()
        except tk.TclError:
            pass
