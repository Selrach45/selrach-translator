from __future__ import annotations

import ctypes
import threading
import tkinter as tk
from tkinter import messagebox

from config import salvar_config
from ui import theme
from ui.components import GlassCard, ScrollableFrame, check, combo, entry, field_label, font, hint, page_header, primary_button, secondary_button

FOCO = "Janela em foco quando apertar a tecla (recomendado)"
ROTULO_TIPO = {"fala": "", "narracao": "Narração", "missao": "Missão", "menu": "Menu", "item": "Item", "outro": ""}


class GamePage:
    def __init__(self, parent: tk.Widget, app):
        self.app = app
        self.sessao = None
        self.perfil = None
        self.legenda = None
        self.painel = None
        self.camada = None
        self._hotkeys: list = []
        self._janelas = []
        self.frame = tk.Frame(parent, bg=theme.BG)
        scroll = ScrollableFrame(self.frame)
        scroll.pack(fill="both", expand=True)
        page_header(scroll.content, "Jogos (tela)", "Traduz qualquer jogo lendo a tela, inclusive jogos online. Não mexe nos arquivos nem injeta nada no jogo.")
        cfg = app.config

        topo = GlassCard(scroll.content, "Tradução", icone="")
        topo.pack(fill="x", padx=28, pady=(0, 14))
        linha = tk.Frame(topo.inner, bg=theme.CARD)
        linha.pack(fill="x", pady=(14, 0))
        self.btn = primary_button(linha, "Iniciar tradução", self.alternar, icone="")
        self.btn.pack(side="left")
        self.status = tk.Label(linha, text="Parado.", bg=theme.CARD, fg=theme.MUTED, font=font(10), anchor="w", justify="left", wraplength=560)
        self.status.pack(side="left", fill="x", expand=True, padx=(14, 0))
        self.log = tk.Text(topo.inner, height=12, bg=theme.FIELD, fg=theme.TEXT, relief="flat", bd=0, wrap="word", padx=14, pady=12,
                           font=font(10), highlightthickness=1, highlightbackground=theme.BORDER, state="disabled", cursor="arrow")
        self.log.pack(fill="both", expand=True, pady=(12, 0))
        self.log.tag_configure("quem", foreground=theme.ACCENT, font=font(9, "bold"))
        self.log.tag_configure("orig", foreground=theme.MUTED, font=font(9))
        self.log.tag_configure("trad", foreground=theme.TEXT, font=font(11), spacing3=10)
        self.log.tag_configure("aviso", foreground=theme.WARNING, font=font(9), spacing3=8)

        conf = GlassCard(scroll.content, "Jogo", icone="")
        conf.pack(fill="x", padx=28, pady=(0, 14))
        grade = tk.Frame(conf.inner, bg=theme.CARD)
        grade.pack(fill="x")
        grade.grid_columnconfigure(0, weight=1, uniform="g")
        grade.grid_columnconfigure(1, weight=1, uniform="g")
        c0 = tk.Frame(grade, bg=theme.CARD)
        c0.grid(row=0, column=0, sticky="ew", padx=(0, 10))
        field_label(c0, "Nome do jogo (cada jogo guarda o seu glossário e dicionário)")
        self.var_jogo = tk.StringVar(value=cfg.get("tela_jogo") or "Azur Promilia")
        self.combo_jogo = combo(c0, self.var_jogo)
        self.combo_jogo.configure(state="normal")
        c1 = tk.Frame(grade, bg=theme.CARD)
        c1.grid(row=0, column=1, sticky="ew", padx=(10, 0))
        field_label(c1, "Janela do jogo")
        self.var_janela = tk.StringVar()
        self.combo_janela = combo(c1, self.var_janela)

        linha2 = tk.Frame(conf.inner, bg=theme.CARD)
        linha2.pack(fill="x", pady=(14, 0))
        secondary_button(linha2, "Selecionar caixa de diálogo", self.selecionar_area, icone="").pack(side="left")
        secondary_button(linha2, "Atualizar janelas", self.atualizar_janelas, icone="").pack(side="left", padx=(8, 0))
        self.lbl_area = tk.Label(linha2, text="", bg=theme.CARD, fg=theme.MUTED, font=font(9))
        self.lbl_area.pack(side="left", padx=(12, 0))

        teclas = tk.Frame(conf.inner, bg=theme.CARD)
        teclas.pack(fill="x", pady=(14, 0))
        self.var_tecla = tk.StringVar(value=cfg.get("tela_tecla", "f9"))
        self.var_tecla_ia = tk.StringVar(value=cfg.get("tela_tecla_ia", "f10"))
        for rotulo, var in (("Menus em cima dos botões:", self.var_tecla), ("IA lê a tela inteira:", self.var_tecla_ia)):
            tk.Label(teclas, text=rotulo, bg=theme.CARD, fg=theme.TEXT_SOFT, font=font(10)).pack(side="left")
            entry(teclas, var, width=6).pack_configure(side="left", fill="none", padx=(8, 22))
        hint(conf.inner, (
            "Menus (F9): lê a tela no seu PC e mostra a tradução em cima de cada botão; o clique passa direto para o jogo. "
            "Cada texto é traduzido uma vez só e fica no dicionário do jogo, então com o tempo quase não gasta API. F9 de novo desliga.\n"
            "Tela inteira (F10): manda um print para o Gemini e mostra tudo num painel (missões, textos longos). Gasta API a cada uso.\n"
            "Deixe o jogo em janela ou em tela cheia sem borda: a tela cheia exclusiva fica por cima da tradução."
        ))
        self.var_auto = tk.BooleanVar(value=bool(cfg.get("tela_auto", False)))
        check(conf.inner, "Traduzir também o diálogo da história sozinho (gasta API a cada fala)", self.var_auto)

        gl = GlassCard(scroll.content, "Glossário e dicionário", icone="")
        gl.pack(fill="x", padx=28, pady=(0, 28))
        hint(gl.inner, "Glossário: uma linha por termo, japonês = português. Ex.: 指揮官 = Comandante. A IA usa exatamente essas grafias.")
        self.txt_gloss = tk.Text(gl.inner, height=7, bg=theme.FIELD, fg=theme.TEXT, insertbackground=theme.TEXT, relief="flat", bd=0,
                                 font=font(10), padx=12, pady=10, highlightthickness=1, highlightbackground=theme.BORDER, highlightcolor=theme.ACCENT)
        self.txt_gloss.pack(fill="x", pady=(10, 0))
        field_label(gl.inner, "Notas (personalidade dos personagens, tom do jogo...)")
        self.txt_notas = tk.Text(gl.inner, height=3, bg=theme.FIELD, fg=theme.TEXT, insertbackground=theme.TEXT, relief="flat", bd=0,
                                 font=font(10), padx=12, pady=10, highlightthickness=1, highlightbackground=theme.BORDER, highlightcolor=theme.ACCENT)
        self.txt_notas.pack(fill="x")
        botoes = tk.Frame(gl.inner, bg=theme.CARD)
        botoes.pack(fill="x", pady=(10, 0))
        self.btn_dic = secondary_button(botoes, "Dicionário dos menus", self.abrir_dicionario, icone="")
        self.btn_dic.pack(side="left")
        secondary_button(botoes, "Salvar glossário", self.salvar_glossario, icone="").pack(side="right")

        self.var_jogo.trace_add("write", lambda *_: self.carregar_perfil())
        self.atualizar_janelas()
        self.carregar_perfil()

    def carregar_perfil(self) -> None:
        from tela.visao import PerfilJogo, listar_perfis

        nome = self.var_jogo.get().strip() or "Azur Promilia"
        self.perfil = PerfilJogo(nome)
        if self.perfil.nome == "Azur Promilia" and not self.perfil.glossario:
            self.perfil.glossario = {"指揮官": "Comandante", "アズールプロミリア": "Azur Promilia"}
        self.combo_jogo.configure(values=sorted(set(listar_perfis() + [nome])))
        self.txt_gloss.delete("1.0", "end")
        self.txt_gloss.insert("1.0", "\n".join(f"{k} = {v}" for k, v in self.perfil.glossario.items()))
        self.txt_notas.delete("1.0", "end")
        self.txt_notas.insert("1.0", self.perfil.notas)
        a = self.perfil.area
        self.lbl_area.configure(text=f"Caixa: {a[2] - a[0]}x{a[3] - a[1]} em ({a[0]}, {a[1]})" if a else "Nenhuma caixa de diálogo selecionada.")
        self.btn_dic.configure(text=f"Dicionário dos menus ({len(self.perfil.dicionario)})")
        self.app.config["tela_jogo"] = nome

    def salvar_glossario(self) -> None:
        g = {}
        for linha in self.txt_gloss.get("1.0", "end").splitlines():
            if "=" in linha:
                k, v = linha.split("=", 1)
                if k.strip() and v.strip():
                    g[k.strip()] = v.strip()
        self.perfil.glossario = g
        self.perfil.notas = self.txt_notas.get("1.0", "end").strip()
        self.perfil.salvar()
        self._status(f"Glossário salvo ({len(g)} termos).")

    def abrir_dicionario(self) -> None:
        from ui.dicionario import EditorDicionario

        EditorDicionario(self.app.root, self.perfil, ao_fechar=self.carregar_perfil)

    def atualizar_janelas(self) -> None:
        try:
            from vn_hook.sessao import listar_janelas

            self._janelas = listar_janelas()
        except Exception:
            self._janelas = []
        valores = [FOCO] + [j.rotulo() for j in self._janelas]
        self.combo_janela.configure(values=valores)
        if self.var_janela.get() not in valores:
            self.var_janela.set(FOCO)

    def selecionar_area(self) -> None:
        from seletor_area import obter_area_selecionada

        self.app.root.withdraw()
        self.app.root.update()
        try:
            area = obter_area_selecionada(master=self.app.root)
        finally:
            self.app.root.deiconify()
        if area:
            self.perfil.area = list(area)
            self.perfil.salvar()
            self.carregar_perfil()

    def _salvar_config(self) -> None:
        self.app.config["tela_auto"] = bool(self.var_auto.get())
        self.app.config["tela_tecla"] = (self.var_tecla.get() or "f9").strip().lower()
        self.app.config["tela_tecla_ia"] = (self.var_tecla_ia.get() or "f10").strip().lower()
        salvar_config(self.app.config)

    def alternar(self) -> None:
        if self.sessao is not None:
            self.parar()
            return
        if self.var_auto.get() and not self.perfil.area:
            messagebox.showinfo("Jogos (tela)", "Para o diálogo automático, selecione a caixa de diálogo do jogo (ou desmarque essa opção).")
            return
        self.salvar_glossario()
        self._salvar_config()
        from tela import menus
        from tela.sessao import SessaoTela

        ui = lambda fn, *a: self.app.root.after(0, fn, *a)  # noqa: E731
        area = tuple(self.perfil.area) if self.var_auto.get() else None
        self.sessao = SessaoTela(self.perfil, area, lambda r, m: ui(self._resultado, r, m), lambda s: ui(self._status, s))
        self.sessao.iniciar()
        self._abrir_legenda()
        self.app.root.iconify()
        cfg = self.app.config
        try:
            import keyboard

            self._hotkeys = [
                keyboard.add_hotkey(cfg["tela_tecla"], lambda: ui(self.alternar_menus)),
                keyboard.add_hotkey(cfg["tela_tecla_ia"], lambda: ui(self.traduzir_tela_inteira)),
            ]
        except Exception as erro:
            self._status(f"Não consegui registrar a tecla: {erro}")

        def preparar():
            menus.carregar_ocr(log=lambda m: ui(self._status, m))
            ui(self._status, f"Pronto. {cfg['tela_tecla'].upper()} traduz os menus, {cfg['tela_tecla_ia'].upper()} lê a tela inteira.")

        threading.Thread(target=preparar, daemon=True).start()
        self.btn.configure(text="Parar tradução", cor=theme.DANGER_BG, cor_hover=theme.DANGER_HOVER)

    def parar(self) -> None:
        if self.sessao is not None:
            self.sessao.parar()
            self.sessao = None
        if self._hotkeys:
            import keyboard

            for hk in self._hotkeys:
                try:
                    keyboard.remove_hotkey(hk)
                except Exception:
                    pass
        self._hotkeys = []
        for ov in (self.camada, self.legenda, self.painel):
            if ov is not None:
                try:
                    ov.destruir()
                except Exception:
                    pass
        self.camada = self.legenda = self.painel = None
        self.btn.configure(text="Iniciar tradução", cor=theme.ACCENT_DARK, cor_hover=theme.ACCENT_HOVER)
        self._status("Parado.")

    def _hwnd_alvo(self) -> int:
        rot = self.var_janela.get()
        if rot in ("", FOCO):
            return int(ctypes.windll.user32.GetForegroundWindow() or 0)
        for j in self._janelas:
            if j.rotulo() == rot:
                return j.hwnd
        return 0

    def _janela_rect(self):
        from vn_hook.sessao import retangulo_janela

        hwnd = self._hwnd_alvo()
        return retangulo_janela(hwnd) if hwnd else None

    def alternar_menus(self) -> None:
        if self.sessao is None:
            return
        if self.camada is not None and self.sessao.menus_ativo:
            self.sessao.parar_menus()
            self.camada.esconder()
            self._status("Menus desligados.")
            return
        from tela.rotulos import CamadaRotulos
        from vn_hook.sessao import retangulo_janela

        hwnd = self._hwnd_alvo()
        if self.camada is None:
            self.camada = CamadaRotulos(self.app.root)
        self._status("Lendo os menus...")
        u = ctypes.windll.user32
        obter = (lambda: retangulo_janela(hwnd)) if hwnd else (lambda: (0, 0, u.GetSystemMetrics(0), u.GetSystemMetrics(1)))
        ui = lambda fn, *a: self.app.root.after(0, fn, *a)  # noqa: E731
        self.sessao.iniciar_menus(obter, lambda rect, rotulos, info: ui(self._mostrar_rotulos, rect, rotulos, info))

    def _mostrar_rotulos(self, rect, rotulos, info) -> None:
        if self.camada is None or self.sessao is None or not self.sessao.menus_ativo:
            return
        if not rotulos:
            self.camada.esconder()
            if info:
                self._status("Nenhum texto em japonês nesta tela.")
            return
        self.camada.mostrar(rect, rotulos)
        if info:
            self._status(f"Menus: {info}. Dicionário: {len(self.perfil.dicionario)} textos.")

    def traduzir_tela_inteira(self) -> None:
        if self.sessao is None:
            return
        if self.painel is not None:
            self.painel.destruir()
            self.painel = None
            return
        rect = self._janela_rect() or (0, 0, self.app.root.winfo_screenwidth(), self.app.root.winfo_screenheight())
        self.sessao.traduzir_retangulo(rect)

    def _abrir_legenda(self) -> None:
        if not (self.var_auto.get() and self.perfil.area):
            return
        from overlay import TelaOverlay

        l, t, r, b = self.perfil.area
        h = max(90, int((b - t) * 0.7))
        topo = max(0, t - h - 8)
        self.legenda = TelaOverlay((l, topo, r, topo + h), master=self.app.root, texto_inicial="Aguardando diálogo...",
                                   alpha=float(self.app.config.get("overlay_alpha", 0.88)))
        self.legenda.excluir_da_captura()

    def _resultado(self, res, modo: str) -> None:
        if self.sessao is None:
            return
        if res.erro:
            self._escrever([(f"Aviso: {res.erro}\n", "aviso")])
            return
        if not res.textos:
            return
        info = "cache" if res.do_cache else f"{res.segundos}s"
        if modo == "dialogo":
            t = res.textos[0]
            quem = t.falante_pt or ROTULO_TIPO.get(t.tipo, "")
            fala = " ".join(x.traducao for x in res.textos)
            if self.legenda is not None:
                self.legenda.atualizar_texto((f"{quem}: " if quem else "") + fala)
            self._escrever([(f"{quem or 'Diálogo'}  ·  {info}\n", "quem")] + [(x.original + "\n", "orig") for x in res.textos] + [(fala + "\n", "trad")])
            return
        linhas = []
        for x in res.textos:
            rot = x.falante_pt or ROTULO_TIPO.get(x.tipo, "")
            linhas.append((f"[{rot}] " if rot else "") + x.traducao)
        self._abrir_painel("\n\n".join(linhas))
        self._escrever([(f"Tela inteira  ·  {info}\n", "quem")] + [(l + "\n", "trad") for l in linhas])
        self._status(f"Tela traduzida. Aperte {self.app.config.get('tela_tecla_ia', 'f10').upper()} de novo para fechar o painel.")

    def _abrir_painel(self, texto: str) -> None:
        from overlay import TelaOverlay

        if self.painel is not None:
            self.painel.destruir()
        l, t, r, b = self._janela_rect() or (0, 0, self.app.root.winfo_screenwidth(), self.app.root.winfo_screenheight())
        largura = min(560, max(360, (r - l) // 3))
        self.painel = TelaOverlay((r - largura - 20, t + 60, r - 20, min(b - 60, t + 60 + 520)), master=self.app.root,
                                  texto_inicial=texto, alpha=0.93)
        self.painel.excluir_da_captura()

    def _status(self, msg: str) -> None:
        self.status.configure(text=msg, fg=theme.TEXT_SOFT)

    def _escrever(self, partes) -> None:
        self.log.configure(state="normal")
        for texto, tag in partes:
            self.log.insert("end", texto, tag)
        self.log.see("end")
        self.log.configure(state="disabled")
