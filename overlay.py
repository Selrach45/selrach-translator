from __future__ import annotations

import ctypes
import os
import threading
import tkinter as tk


WDA_NONE = 0x00000000
WDA_EXCLUDEFROMCAPTURE = 0x00000011
GA_ROOT = 2


class TelaOverlay:
    def __init__(self, area, master=None, texto_inicial="Aguardando...", alpha=0.78):
        esquerda, topo, direita, baixo = area
        largura = max(280, direita - esquerda)
        altura = max(86, baixo - topo)

        self._thread_id = threading.get_ident()
        self._alpha = float(alpha)
        self._hwnd = None
        self._capture_mode = None
        self.janela = tk.Toplevel(master) if master is not None else tk.Tk()
        self.janela.title("Tradutor Overlay")
        self.janela.geometry(f"{largura}x{altura}+{esquerda}+{topo}")
        self.janela.attributes("-topmost", True)
        self.janela.overrideredirect(True)

        try:
            self.janela.attributes("-alpha", self._alpha)
        except Exception:
            pass

        self.cor_fundo = "#07111f"
        self.cor_card = "#0d2038"
        self.janela.configure(bg=self.cor_fundo)

        self.card = tk.Frame(
            self.janela,
            bg=self.cor_card,
            highlightthickness=1,
            highlightbackground="#86d9ff",
            highlightcolor="#86d9ff",
        )
        self.card.pack(expand=True, fill="both", padx=6, pady=6)

        self.texto_label = tk.Label(
            self.card,
            text=texto_inicial,
            font=("Segoe UI", 15, "bold"),
            fg="#f7fbff",
            bg=self.cor_card,
            wraplength=max(120, largura - 28),
            justify="left",
            anchor="nw",
        )
        self.texto_label.pack(expand=True, fill="both", padx=12, pady=10)

        self._drag_x = 0
        self._drag_y = 0
        self.janela.bind("<ButtonPress-3>", self._iniciar_arrasto)
        self.janela.bind("<B3-Motion>", self._arrastar)
        self.card.bind("<ButtonPress-3>", self._iniciar_arrasto)
        self.card.bind("<B3-Motion>", self._arrastar)
        self.texto_label.bind("<ButtonPress-3>", self._iniciar_arrasto)
        self.texto_label.bind("<B3-Motion>", self._arrastar)

        try:
            self.janela.update_idletasks()
            self._resolver_hwnd()
        except Exception:
            pass

    def _resolver_hwnd(self):
        if os.name != "nt":
            return None
        if self._hwnd:
            return self._hwnd
        try:
            user32 = ctypes.windll.user32
            hwnd_tk = int(self.janela.winfo_id())
            hwnd_root = int(user32.GetAncestor(hwnd_tk, GA_ROOT))
            self._hwnd = hwnd_root or hwnd_tk
            return self._hwnd
        except Exception:
            return None

    def _set_display_affinity(self, value: int) -> bool:
        if os.name != "nt":
            return False
        try:
            hwnd = self._resolver_hwnd()
            if not hwnd:
                return False
            ok = bool(ctypes.windll.user32.SetWindowDisplayAffinity(hwnd, value))
            return ok
        except Exception:
            return False

    def excluir_da_captura(self) -> bool:
        self._fixo_fora_da_captura = self._set_display_affinity(WDA_EXCLUDEFROMCAPTURE)
        return self._fixo_fora_da_captura

    def preparar_captura(self) -> str:
        # tira a legenda dos prints sem sumir da tela; sem a API, fica invisível só durante a captura
        if self._set_display_affinity(WDA_EXCLUDEFROMCAPTURE):
            self._capture_mode = "affinity"
            return self._capture_mode

        self._capture_mode = "alpha"
        try:
            self.janela.attributes("-alpha", 0.0)
            self.janela.update_idletasks()
            self.janela.update()
        except Exception:
            self._capture_mode = "withdraw"
            self.esconder()
        return self._capture_mode

    def finalizar_captura(self, modo: str | None = None) -> None:
        modo = modo or self._capture_mode
        if modo == "affinity":
            self._set_display_affinity(WDA_NONE)
        elif modo == "alpha":
            try:
                self.janela.attributes("-alpha", self._alpha)
                self.janela.lift()
                self.janela.update_idletasks()
            except Exception:
                pass
        elif modo == "withdraw":
            self.mostrar()
        self._capture_mode = None

    def _iniciar_arrasto(self, event):
        self._drag_x = event.x
        self._drag_y = event.y

    def _arrastar(self, event):
        x = self.janela.winfo_x() + event.x - self._drag_x
        y = self.janela.winfo_y() + event.y - self._drag_y
        self.janela.geometry(f"+{x}+{y}")

    def atualizar_texto(self, novo_texto: str):
        def aplicar():
            self.texto_label.config(text=novo_texto)

        if threading.get_ident() == self._thread_id:
            aplicar()
        else:
            try:
                self.janela.after(0, aplicar)
            except Exception:
                pass

    def esconder(self):
        try:
            self.janela.withdraw()
            self.janela.update_idletasks()
            self.janela.update()
        except Exception:
            pass

    def mostrar(self):
        try:
            self.janela.deiconify()
            self.janela.lift()
            self.janela.update_idletasks()
        except Exception:
            pass

    def destruir(self):
        try:
            # Evita deixar afinidade de captura presa ao destruir a janela.
            self._set_display_affinity(WDA_NONE)
            self.janela.destroy()
        except Exception:
            pass

    def iniciar(self):
        pass
