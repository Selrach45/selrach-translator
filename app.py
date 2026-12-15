from __future__ import annotations

import threading
import tkinter as tk

from config import carregar_config, registrar_erro, salvar_config
from ui import theme
from ui.components import NavButton, font
from ui.pages.game_page import GamePage
from ui.pages.home_page import HomePage
from ui.pages.settings_page import SettingsPage
from ui.pages.text_page import TextPage
from ui.pages.vn_page import VisualNovelPage
from ui.pages.voice_page import VoicePage


class App:
    def __init__(self):
        self.config = carregar_config()
        self.root = tk.Tk()
        self.root.report_callback_exception = registrar_erro
        theme.apply_theme(self.root)
        self.pagina_atual = ""
        self.nav: dict[str, NavButton] = {}
        self.status_var = tk.StringVar(value="")
        self.root.grid_rowconfigure(0, weight=1)
        self.root.grid_columnconfigure(1, weight=1)

        lateral = tk.Frame(self.root, bg=theme.SIDEBAR, width=236)
        lateral.grid(row=0, column=0, rowspan=2, sticky="nsew")
        lateral.grid_propagate(False)
        tk.Frame(self.root, bg=theme.BORDER_SOFT, width=1).grid(row=0, column=0, rowspan=2, sticky="nse")
        marca = tk.Frame(lateral, bg=theme.SIDEBAR)
        marca.pack(fill="x", padx=20, pady=(24, 22))
        tk.Label(marca, text="", bg=theme.SIDEBAR, fg=theme.ACCENT, font=(theme.FONT_ICONS, 20)).pack(side="left", padx=(0, 10))
        txt = tk.Frame(marca, bg=theme.SIDEBAR)
        txt.pack(side="left")
        tk.Label(txt, text="Selrach", bg=theme.SIDEBAR, fg=theme.TEXT, font=(theme.FONT_DISPLAY, 16, "bold")).pack(anchor="w")
        tk.Label(txt, text="Tradutor", bg=theme.SIDEBAR, fg=theme.MUTED, font=font(9)).pack(anchor="w")
        for nome in theme.PAGINAS:
            b = NavButton(lateral, nome, lambda n=nome: self.ir_para(n))
            b.pack(fill="x", padx=10, pady=1)
            self.nav[nome] = b

        conteudo = tk.Frame(self.root, bg=theme.BG)
        conteudo.grid(row=0, column=1, sticky="nsew")
        conteudo.grid_rowconfigure(0, weight=1)
        conteudo.grid_columnconfigure(0, weight=1)
        classes = {
            "Início": HomePage, "Visual Novel": VisualNovelPage, "Jogos (tela)": GamePage,
            "Voz": VoicePage, "Texto": TextPage, "Configurações": SettingsPage,
        }
        self.pages = {nome: cls(conteudo, self) for nome, cls in classes.items()}
        for page in self.pages.values():
            page.frame.grid(row=0, column=0, sticky="nsew")
        rodape = tk.Frame(self.root, bg=theme.BG)
        rodape.grid(row=1, column=1, sticky="ew")
        tk.Label(rodape, textvariable=self.status_var, bg=theme.BG, fg=theme.DIM, font=font(9), anchor="w").pack(fill="x", padx=28, pady=(0, 10))

        self._registrar_teclas()
        self.ir_para("Início")
        self.root.protocol("WM_DELETE_WINDOW", self.fechar)
        self.root.after(2500, self._atualizar)

    def ir_para(self, nome: str) -> None:
        if nome not in self.pages:
            return
        self.pagina_atual = nome
        self.pages[nome].frame.tkraise()
        for n, b in self.nav.items():
            b.definir_ativo(n == nome)
        self._atualizar_pagina()

    def _atualizar_pagina(self) -> None:
        refresh = getattr(self.pages.get(self.pagina_atual), "refresh", None)
        if callable(refresh):
            refresh()

    def _atualizar(self) -> None:
        self._atualizar_pagina()
        self.root.after(2500, self._atualizar)

    def salvar_config(self) -> None:
        salvar_config(self.config)

    def _registrar_teclas(self) -> None:
        try:
            import keyboard

            keyboard.add_hotkey("f6", lambda: self.root.after(0, self.traduzir_clipboard, True))
            keyboard.add_hotkey("f7", lambda: self.root.after(0, self.traduzir_clipboard, False))
        except Exception as erro:
            self.status_var.set(f"As teclas F6/F7 não funcionaram: {erro}")

    def traduzir_clipboard(self, para_alvo: bool) -> None:
        try:
            texto = self.root.clipboard_get().strip()
        except tk.TclError:
            texto = ""
        if not texto:
            self.status_var.set("Copie um texto antes de usar F6/F7.")
            return
        alvo = self.config.get("texto_destino_padrao", "en")
        origem, destino = ("pt", alvo) if para_alvo else ("auto", "pt")
        self.status_var.set("Traduzindo o texto copiado...")

        def tarefa():
            from tradutor import traduzir

            trad, _quem = traduzir(texto, origem, destino)
            self.root.after(0, self._clipboard_pronto, trad)

        threading.Thread(target=tarefa, daemon=True).start()

    def _clipboard_pronto(self, trad: str) -> None:
        if not trad:
            self.status_var.set("Não consegui traduzir o texto copiado.")
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(trad)
        self.status_var.set(f"Copiado: {trad[:120]}")

    def fechar(self) -> None:
        for page in self.pages.values():
            parar = getattr(page, "parar", None)
            if callable(parar):
                try:
                    parar()
                except Exception:
                    pass
        self.root.destroy()

    def iniciar(self) -> None:
        self.root.mainloop()
