from __future__ import annotations

import threading
import tkinter as tk

from ui import theme
from ui.components import GlassCard, ScrollableFrame, combo, field_label, font, hint, page_header, primary_button, secondary_button, text_box


class TextPage:
    def __init__(self, parent: tk.Widget, app):
        self.app = app
        self.frame = tk.Frame(parent, bg=theme.BG)
        scroll = ScrollableFrame(self.frame)
        scroll.pack(fill="both", expand=True)
        page_header(scroll.content, "Texto", "Tradução de mensagens de chat no tom de uma conversa entre amigos.")

        card = GlassCard(scroll.content, "Mensagem", icone="")
        card.pack(fill="both", expand=True, padx=28, pady=(0, 12))
        field_label(card.inner, "Idioma do seu amigo")
        self.var_idioma = tk.StringVar(value=theme.nome_idioma(app.config.get("texto_destino_padrao", "en")))
        combo(card.inner, self.var_idioma, list(theme.IDIOMAS))
        self.var_idioma.trace_add("write", lambda *_: self._salvar_idioma())

        field_label(card.inner, "Texto")
        self.entrada = text_box(card.inner, height=6)
        linha = tk.Frame(card.inner, bg=theme.CARD)
        linha.pack(fill="x", pady=(10, 8))
        primary_button(linha, "Português → idioma dele", lambda: self._traduzir(True), icone="").pack(side="left", fill="x", expand=True, padx=(0, 6))
        secondary_button(linha, "Idioma dele → português", lambda: self._traduzir(False), icone="").pack(side="left", fill="x", expand=True, padx=(6, 0))

        field_label(card.inner, "Resultado")
        self.saida = text_box(card.inner, height=5)
        rodape = tk.Frame(card.inner, bg=theme.CARD)
        rodape.pack(fill="x", pady=(10, 0))
        secondary_button(rodape, "Copiar resultado", self._copiar, icone="").pack(side="left")
        self.info = tk.Label(rodape, text="", bg=theme.CARD, fg=theme.MUTED, font=font(9))
        self.info.pack(side="left", padx=(12, 0))
        hint(card.inner, "Em qualquer janela: copie a mensagem e aperte F6 (português → idioma dele) ou F7 (qualquer idioma → português). "
                         "A tradução vai direto para a área de transferência.")

    def _salvar_idioma(self) -> None:
        self.app.config["texto_destino_padrao"] = theme.IDIOMAS.get(self.var_idioma.get(), "en")
        self.app.salvar_config()

    def _traduzir(self, para_alvo: bool) -> None:
        texto = self.entrada.get("1.0", "end").strip()
        if not texto:
            return
        alvo = theme.IDIOMAS.get(self.var_idioma.get(), "en")
        origem, destino = ("pt", alvo) if para_alvo else ("auto", "pt")
        self.info.configure(text="Traduzindo...")

        def tarefa():
            from tradutor import traduzir

            trad, quem = traduzir(texto, origem, destino)
            self.app.root.after(0, self._mostrar, trad, quem)

        threading.Thread(target=tarefa, daemon=True).start()

    def _mostrar(self, trad: str, quem: str) -> None:
        self.saida.delete("1.0", "end")
        self.saida.insert("1.0", trad)
        self.info.configure(text=f"via {quem}" if trad else "Não consegui traduzir.")

    def _copiar(self) -> None:
        texto = self.saida.get("1.0", "end").strip()
        if texto:
            self.app.root.clipboard_clear()
            self.app.root.clipboard_append(texto)
            self.info.configure(text="Copiado.")
