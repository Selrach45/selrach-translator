from __future__ import annotations

import threading
import tkinter as tk

from ui import theme
from ui.components import GlassCard, font, page_header, secondary_button

CARTOES = [
    ("Visual Novel", "Traduz o jogo inteiro de uma vez (patch) ou lê o texto ao vivo direto do jogo."),
    ("Jogos (tela)", "Qualquer jogo em japonês, inclusive online: menus traduzidos em cima dos botões."),
    ("Voz", "Call no Discord: o amigo é traduzido sozinho e você fala com a sua voz no idioma dele."),
    ("Texto", "Tradução rápida de mensagens. F6 e F7 funcionam em qualquer janela."),
]


class HomePage:
    def __init__(self, parent: tk.Widget, app):
        self.app = app
        self.frame = tk.Frame(parent, bg=theme.BG)
        page_header(self.frame, "Início", "Escolha o que traduzir.")

        grade = tk.Frame(self.frame, bg=theme.BG)
        grade.pack(fill="x", padx=28)
        grade.grid_columnconfigure(0, weight=1, uniform="home")
        grade.grid_columnconfigure(1, weight=1, uniform="home")
        for i, (titulo, texto) in enumerate(CARTOES):
            card = GlassCard(grade, titulo, texto, icone=theme.ICONES.get(titulo))
            card.grid(row=i // 2, column=i % 2, sticky="nsew", padx=6, pady=6)
            secondary_button(card.inner, "Abrir", lambda t=titulo: app.ir_para(t), icone="").pack(anchor="w", pady=(14, 0))

        check = GlassCard(self.frame, "Antes de usar", icone="")
        check.pack(fill="x", padx=34, pady=(12, 20))
        self.itens: dict[str, tuple[tk.Label, tk.Label]] = {}
        for chave, rotulo in (("chave", "Chave do Gemini"), ("gpu", "Placa de vídeo"), ("voz", "Amostra da sua voz"),
                              ("cabo", "Cabo virtual (VB-CABLE)"), ("hook", "LunaHook (VN ao vivo)")):
            linha = tk.Frame(check.inner, bg=theme.CARD)
            linha.pack(fill="x", pady=(10, 0))
            sinal = tk.Label(linha, text="", bg=theme.CARD, fg=theme.DIM, font=(theme.FONT_ICONS, 10))
            sinal.pack(side="left", padx=(0, 10))
            tk.Label(linha, text=rotulo, bg=theme.CARD, fg=theme.TEXT_SOFT, font=font(10, "bold"), width=22, anchor="w").pack(side="left")
            info = tk.Label(linha, text="verificando...", bg=theme.CARD, fg=theme.MUTED, font=font(9), anchor="w")
            info.pack(side="left", fill="x", expand=True)
            self.itens[chave] = (sinal, info)
        self._gpu = None
        threading.Thread(target=self._detectar_gpu, daemon=True).start()

    def _detectar_gpu(self) -> None:
        try:
            import torch

            self._gpu = torch.cuda.get_device_name(0) if torch.cuda.is_available() else ""
        except Exception:
            self._gpu = ""

    def _marcar(self, chave: str, ok: bool, texto: str, aviso: bool = False) -> None:
        sinal, info = self.itens[chave]
        cor = theme.SUCCESS if ok else (theme.WARNING if aviso else theme.DANGER)
        sinal.configure(text="" if ok else "", fg=cor)
        info.configure(text=texto)

    def refresh(self) -> None:
        import gemini
        from config import APP_DIR, amostra_de_voz

        cfg = self.app.config
        self._marcar("chave", bool(gemini.chave(cfg)), "configurada" if gemini.chave(cfg) else "falta: coloque em Configurações")
        if self._gpu is not None:
            self._marcar("gpu", bool(self._gpu), self._gpu or "sem placa NVIDIA: voz e OCR vão ficar lentos", aviso=True)
        self._marcar("voz", amostra_de_voz(cfg).is_file(), "ok" if amostra_de_voz(cfg).is_file() else "grave na página Voz (só para a voz clonada)", aviso=True)
        voz = self.app.pages.get("Voz")
        tem_cabo = bool(getattr(voz, "cabos", None))
        self._marcar("cabo", tem_cabo, "encontrado" if tem_cabo else "falta: sem ele o amigo não ouve a sua voz traduzida", aviso=True)
        hook = (APP_DIR / "vn_hook" / "bin" / "LunaHost64.dll").exists()
        self._marcar("hook", hook, "instalado" if hook else "falta: rode o instalar.bat (só para VN ao vivo)", aviso=True)
