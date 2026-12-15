from __future__ import annotations

import os
import threading
import tkinter as tk
import webbrowser
from datetime import datetime
from tkinter import messagebox

import gemini
from config import DATA_DIR, DEFAULT_CONFIG, MODELOS_HOOK, MODELOS_RAPIDOS, MODELOS_ROTEIRO, MODELOS_VISAO
from ui import theme
from ui.components import GlassCard, ScrollableFrame, check, combo, entry, field_label, font, hint, page_header, primary_button, secondary_button

WHISPER = {
    "medium": "Medium (padrão, ~1,5 GB)",
    "small": "Small (mais leve, erra mais)",
    "turbo": "Turbo (mais rápido e preciso, baixa ~1,6 GB)",
}


class SettingsPage:
    def __init__(self, parent: tk.Widget, app):
        self.app = app
        cfg = app.config
        self.frame = tk.Frame(parent, bg=theme.BG)
        scroll = ScrollableFrame(self.frame)
        scroll.pack(fill="both", expand=True)
        page_header(scroll.content, "Configurações", "Chave do Gemini, desempenho e aparência.")

        api = GlassCard(scroll.content, "Chave do Gemini", icone="")
        api.pack(fill="x", padx=28, pady=(0, 12))
        hint(api.inner, "Toda tradução com IA usa o Gemini. A chave é grátis: entre com a sua conta Google no AI Studio, "
                        "clique em Create API key e cole aqui. Ela fica salva só neste PC, em data/config.json.")
        linha = tk.Frame(api.inner, bg=theme.CARD)
        linha.pack(fill="x", pady=(12, 0))
        self.var_chave = tk.StringVar(value=cfg.get("gemini_api_key", ""))
        self.campo_chave = entry(linha, self.var_chave, width=40)
        self.campo_chave.configure(show="•")
        self.campo_chave.pack_configure(side="left", fill="x", expand=True)
        secondary_button(linha, "Mostrar", self._mostrar_chave, icone="").pack(side="left", padx=(8, 0))
        botoes = tk.Frame(api.inner, bg=theme.CARD)
        botoes.pack(fill="x", pady=(10, 0))
        primary_button(botoes, "Salvar e testar", self._salvar_chave, icone="").pack(side="left")
        secondary_button(botoes, "Pegar uma chave", lambda: webbrowser.open("https://aistudio.google.com/apikey"), icone="").pack(side="left", padx=(8, 0))
        self.lbl_chave = tk.Label(api.inner, text="", bg=theme.CARD, fg=theme.TEXT_SOFT, font=font(9), anchor="w")
        self.lbl_chave.pack(fill="x", pady=(10, 0))

        cota = GlassCard(scroll.content, "Cota do plano grátis", icone="")
        cota.pack(fill="x", padx=28, pady=(0, 12))
        hint(cota.inner, "Cada modelo tem uma cota diária própria. Quando um acaba, o app passa para o próximo; "
                         "se todos acabarem, usa o Google Tradutor até a cota voltar (meia-noite no horário do Pacífico).")
        self.lbl_cota = tk.Label(cota.inner, text="", bg=theme.CARD, fg=theme.TEXT_SOFT, font=font(9), anchor="w", justify="left")
        self.lbl_cota.pack(fill="x", pady=(10, 0))

        geral = GlassCard(scroll.content, "Desempenho e aparência", icone="")
        geral.pack(fill="x", padx=28, pady=(0, 12))
        field_label(geral.inner, "Reconhecimento de voz (Whisper)")
        self.var_whisper = tk.StringVar(value=WHISPER.get(cfg.get("whisper_model", "medium"), WHISPER["medium"]))
        combo(geral.inner, self.var_whisper, list(WHISPER.values()))
        self.var_cuda = tk.BooleanVar(value=bool(cfg.get("usar_cuda", True)))
        check(geral.inner, "Usar a placa de vídeo (NVIDIA)", self.var_cuda)
        field_label(geral.inner, "Opacidade das legendas (0,3 a 1)")
        self.var_alpha = tk.StringVar(value=str(cfg.get("overlay_alpha", 0.88)).replace(".", ","))
        entry(geral.inner, self.var_alpha, width=6).pack_configure(fill="none", anchor="w")
        for var in (self.var_whisper, self.var_cuda, self.var_alpha):
            var.trace_add("write", lambda *_: self._salvar_geral())

        manut = GlassCard(scroll.content, "Manutenção", icone="")
        manut.pack(fill="x", padx=28, pady=(0, 24))
        linha2 = tk.Frame(manut.inner, bg=theme.CARD)
        linha2.pack(fill="x", pady=(4, 0))
        secondary_button(linha2, "Abrir pasta de dados", lambda: os.startfile(DATA_DIR), icone="").pack(side="left")
        secondary_button(linha2, "Restaurar padrões", self._restaurar, icone="").pack(side="left", padx=(8, 0))

    def _mostrar_chave(self) -> None:
        self.campo_chave.configure(show="" if self.campo_chave.cget("show") else "•")

    def _salvar_chave(self) -> None:
        chave = self.var_chave.get().strip()
        self.app.config["gemini_api_key"] = chave
        self.app.salvar_config()
        alvo = chave or gemini.chave(self.app.config)
        if not alvo:
            self.lbl_chave.configure(text="Nenhuma chave salva.", fg=theme.WARNING)
            return
        self.lbl_chave.configure(text="Testando...", fg=theme.TEXT_SOFT)

        def tarefa():
            ok, msg = gemini.testar_chave(alvo)
            self.app.root.after(0, lambda: self.lbl_chave.configure(text=msg, fg=theme.SUCCESS if ok else theme.DANGER))

        threading.Thread(target=tarefa, daemon=True).start()

    def _salvar_geral(self) -> None:
        cfg = self.app.config
        cfg["whisper_model"] = next((k for k, v in WHISPER.items() if v == self.var_whisper.get()), "medium")
        cfg["usar_cuda"] = bool(self.var_cuda.get())
        try:
            cfg["overlay_alpha"] = max(0.3, min(1.0, float(self.var_alpha.get().replace(",", "."))))
        except ValueError:
            return
        self.app.salvar_config()

    def _restaurar(self) -> None:
        if not messagebox.askyesno("Restaurar padrões", "Voltar as configurações ao padrão? A chave do Gemini continua salva."):
            return
        chave = self.app.config.get("gemini_api_key", "")
        self.app.config.clear()
        self.app.config.update(DEFAULT_CONFIG)
        self.app.config["gemini_api_key"] = chave
        self.app.salvar_config()
        messagebox.showinfo("Restaurar padrões", "Pronto. Feche e abra o app para aplicar tudo.")

    def refresh(self) -> None:
        if not self.lbl_chave.cget("text"):
            origem = "salva no app" if self.app.config.get("gemini_api_key") else "da variável GEMINI_API_KEY"
            self.lbl_chave.configure(text=f"Chave {origem}." if gemini.chave(self.app.config) else "Nenhuma chave configurada.",
                                     fg=theme.TEXT_SOFT if gemini.chave(self.app.config) else theme.WARNING)
        cfg = self.app.config
        modelos = []
        for lista in (cfg.get("vn_lote_models") or MODELOS_ROTEIRO, cfg.get("tela_models") or MODELOS_VISAO,
                      cfg.get("voz_models") or MODELOS_RAPIDOS, cfg.get("vn_hook_models") or MODELOS_HOOK):
            modelos += [m for m in lista if m not in modelos]
        linhas = []
        for m in modelos:
            ate = gemini.bloqueado_ate(m)
            linhas.append(f"{m}: " + (f"sem cota até {datetime.fromtimestamp(ate):%d/%m %H:%M}" if ate else "disponível"))
        self.lbl_cota.configure(text="\n".join(linhas))
