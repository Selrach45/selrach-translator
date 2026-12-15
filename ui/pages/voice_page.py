from __future__ import annotations

import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox

from config import VOICE_SAMPLE_FILE, amostra_de_voz
from ui import theme
from ui.components import GlassCard, LevelMeter, ScrollableFrame, check, combo, entry, field_label, font, hint, page_header, primary_button, secondary_button

PADRAO = "Padrão do Windows"
SO_DISCORD = "Só o Discord (recomendado)"
VOZ_CLONADA = "Minha voz clonada (XTTS)"
VOZ_RAPIDA = "Voz do Google (sem clonagem)"
AUTOMATICO = "Automático (inglês, japonês ou tailandês)"
_PALAVRAS_CABO = ("cable input", "vb-audio virtual", "voicemeeter input", "voicemeeter aux input", "voicemeeter vaio")
TEXTO_AMOSTRA = ("Leia em voz alta, no seu jeito normal de falar: \"Oi, tudo bem? Hoje eu vou jogar com os meus amigos. "
                 "A gente combinou de entrar na call às oito, mas sempre alguém atrasa. Bora ver no que dá.\"")


class VoicePage:
    def __init__(self, parent: tk.Widget, app):
        self.app = app
        self.modo = None
        self.overlay = None
        self.cabos: list[str] = []
        self._carregando = False
        self.frame = tk.Frame(parent, bg=theme.BG)
        scroll = ScrollableFrame(self.frame)
        scroll.pack(fill="both", expand=True)
        page_header(scroll.content, "Voz", "Tradução de call: o amigo é traduzido sozinho; você segura uma tecla e fala com a sua voz no idioma dele.")
        cfg = app.config

        self.card_cabo = GlassCard(scroll.content, "Falta o cabo virtual", icone="")
        hint(self.card_cabo.inner, (
            "Para o amigo ouvir a sua voz traduzida, o app toca o áudio num microfone virtual. "
            "1) Instale o VB-CABLE (grátis) e reinicie o PC.  2) No Discord: Configurações > Voz e vídeo > "
            "Dispositivo de entrada = \"CABLE Output\".  3) Aqui embaixo: Mandar minha voz para = \"CABLE Input\"."
        ))
        linha = tk.Frame(self.card_cabo.inner, bg=theme.CARD)
        linha.pack(fill="x", pady=(12, 0))
        primary_button(linha, "Abrir site do VB-CABLE", lambda: webbrowser.open("https://vb-audio.com/Cable/"), icone="").pack(side="left")
        secondary_button(linha, "Já instalei, procurar de novo", self.atualizar_dispositivos, icone="").pack(side="left", padx=(8, 0))

        conv = self._conv = GlassCard(scroll.content, "Conversa", icone="")
        conv.pack(fill="x", padx=28, pady=(0, 14))
        topo = tk.Frame(conv.inner, bg=theme.CARD)
        topo.pack(fill="x", pady=(14, 0))
        self.btn = primary_button(topo, "Iniciar tradução da call", self.alternar, icone="")
        self.btn.pack(side="left")
        self.status = tk.Label(topo, text="Parado.", bg=theme.CARD, fg=theme.MUTED, font=font(10), anchor="w", justify="left", wraplength=520)
        self.status.pack(side="left", fill="x", expand=True, padx=(14, 0))
        medidores = tk.Frame(conv.inner, bg=theme.CARD)
        medidores.pack(fill="x", pady=(14, 6))
        medidores.grid_columnconfigure(1, weight=1)
        medidores.grid_columnconfigure(3, weight=1)
        tk.Label(medidores, text="Você", bg=theme.CARD, fg=theme.TEXT_SOFT, font=font(9, "bold")).grid(row=0, column=0, padx=(0, 8))
        self.nivel_mic = LevelMeter(medidores, theme.ACCENT)
        self.nivel_mic.grid(row=0, column=1, sticky="ew", padx=(0, 18))
        tk.Label(medidores, text="Amigo", bg=theme.CARD, fg=theme.TEXT_SOFT, font=font(9, "bold")).grid(row=0, column=2, padx=(0, 8))
        self.nivel_amigo = LevelMeter(medidores, theme.ACCENT_2)
        self.nivel_amigo.grid(row=0, column=3, sticky="ew")
        self.log = tk.Text(conv.inner, height=14, bg=theme.FIELD, fg=theme.TEXT, relief="flat", bd=0, wrap="word", padx=14, pady=12,
                           font=font(10), highlightthickness=1, highlightbackground=theme.BORDER, state="disabled", cursor="arrow")
        self.log.pack(fill="both", expand=True, pady=(10, 0))
        self.log.tag_configure("quem_amigo", foreground=theme.ACCENT_2, font=font(9, "bold"))
        self.log.tag_configure("quem_eu", foreground=theme.ACCENT, font=font(9, "bold"))
        self.log.tag_configure("orig", foreground=theme.MUTED, font=font(9))
        self.log.tag_configure("trad", foreground=theme.TEXT, font=font(11), spacing3=10)
        self.log.tag_configure("erro", foreground=theme.WARNING, font=font(9), spacing3=8)
        secondary_button(conv.inner, "Limpar conversa", self._limpar, icone="").pack(anchor="e", pady=(8, 0))

        conf = GlassCard(scroll.content, "Configuração", icone="")
        conf.pack(fill="x", padx=28, pady=(0, 14))
        grade = tk.Frame(conf.inner, bg=theme.CARD)
        grade.pack(fill="x")
        grade.grid_columnconfigure(0, weight=1, uniform="v")
        grade.grid_columnconfigure(1, weight=1, uniform="v")

        def celula(r, c, rotulo):
            f = tk.Frame(grade, bg=theme.CARD)
            f.grid(row=r, column=c, sticky="ew", padx=(0 if c == 0 else 10, 0 if c == 1 else 10))
            field_label(f, rotulo)
            return f

        idioma = cfg.get("voz_idioma_amigo") or "en"
        self.var_idioma = tk.StringVar(value=AUTOMATICO if idioma == "auto" else theme.nome_idioma(idioma))
        combo(celula(0, 0, "Idioma do amigo"), self.var_idioma, [AUTOMATICO] + list(theme.IDIOMAS))
        self.var_tecla = tk.StringVar(value=str(cfg.get("tecla_falar", "alt")))
        entry(celula(0, 1, "Tecla para falar (segure enquanto fala)"), self.var_tecla)
        self.var_mic = tk.StringVar()
        self.combo_mic = combo(celula(1, 0, "Seu microfone"), self.var_mic)
        self.var_fonte = tk.StringVar()
        self.combo_fonte = combo(celula(1, 1, "Ouvir o amigo de"), self.var_fonte)
        self.var_cabo = tk.StringVar()
        self.combo_cabo = combo(celula(2, 0, "Mandar minha voz traduzida para"), self.var_cabo)
        self.var_voz = tk.StringVar(value=VOZ_RAPIDA if cfg.get("voz_tts_motor") == "gtts" else VOZ_CLONADA)
        combo(celula(2, 1, "Voz"), self.var_voz, [VOZ_CLONADA, VOZ_RAPIDA])
        self.var_monitor = tk.BooleanVar(value=bool(cfg.get("voz_monitorar", True)))
        check(conf.inner, "Ouvir a minha voz traduzida no meu fone também", self.var_monitor)
        self.var_legenda = tk.BooleanVar(value=bool(cfg.get("voz_legenda", True)))
        check(conf.inner, "Mostrar legenda flutuante por cima do jogo", self.var_legenda)
        hint(conf.inner, "No automático, a sua voz sai no último idioma que o amigo falou. Se o jogo usa ALT ou CTRL, "
                         "troque a tecla: caps lock, f8 ou page down costumam ficar livres.")

        amostra = GlassCard(scroll.content, "Amostra da sua voz", icone="")
        amostra.pack(fill="x", padx=28, pady=(0, 28))
        hint(amostra.inner, "A voz clonada imita esta gravação. Grave uns 20 segundos num lugar quieto, falando normalmente.")
        linha3 = tk.Frame(amostra.inner, bg=theme.CARD)
        linha3.pack(fill="x", pady=(12, 0))
        self.btn_gravar = secondary_button(linha3, "Gravar agora (20 s)", self._gravar_amostra, icone="")
        self.btn_gravar.pack(side="left")
        secondary_button(linha3, "Usar um arquivo...", self._escolher_amostra, icone="").pack(side="left", padx=(8, 0))
        self.lbl_amostra = tk.Label(amostra.inner, text="", bg=theme.CARD, fg=theme.TEXT_SOFT, font=font(9), anchor="w", justify="left", wraplength=640)
        self.lbl_amostra.pack(fill="x", pady=(10, 0))
        self._mostrar_amostra()

        for var in (self.var_idioma, self.var_tecla, self.var_mic, self.var_fonte, self.var_cabo, self.var_voz, self.var_monitor, self.var_legenda):
            var.trace_add("write", lambda *_: self._salvar())
        self.atualizar_dispositivos()
        self._animar()

    def atualizar_dispositivos(self) -> None:
        try:
            from voz import dispositivos

            entradas, saidas = dispositivos.nomes_entradas(), dispositivos.nomes_saidas()
        except Exception as erro:
            self.status.configure(text=f"Não consegui listar os dispositivos de áudio: {erro}")
            return
        cfg = self.app.config
        self._carregando = True
        self.combo_mic.configure(values=[PADRAO] + entradas)
        self.var_mic.set(cfg.get("voz_microfone") if cfg.get("voz_microfone") in entradas else PADRAO)
        self.combo_fonte.configure(values=[SO_DISCORD] + [f"Tudo que toca em: {s}" for s in saidas])
        fonte = cfg.get("voz_fonte_amigo") or "processo:Discord.exe"
        self.var_fonte.set(SO_DISCORD if fonte.startswith("processo:") else f"Tudo que toca em: {fonte}")
        self.cabos = [s for s in saidas if any(p in s.lower() for p in _PALAVRAS_CABO)]
        self.combo_cabo.configure(values=self.cabos + [s for s in saidas if s not in self.cabos])
        salvo = cfg.get("voz_saida_cabo") or ""
        self.var_cabo.set(salvo if salvo in saidas else (self.cabos[0] if self.cabos else ""))
        self._carregando = False
        if self.cabos:
            self.card_cabo.pack_forget()
        elif not self.card_cabo.winfo_ismapped():
            self.card_cabo.pack(fill="x", padx=28, pady=(0, 14), before=self._conv)
        self._salvar()

    def _salvar(self) -> None:
        if self._carregando:
            return
        cfg = self.app.config
        cfg["voz_idioma_amigo"] = "auto" if self.var_idioma.get() == AUTOMATICO else theme.IDIOMAS.get(self.var_idioma.get(), "en")
        cfg["tecla_falar"] = (self.var_tecla.get() or "alt").strip().lower()
        cfg["voz_microfone"] = "" if self.var_mic.get() in ("", PADRAO) else self.var_mic.get()
        f = self.var_fonte.get()
        cfg["voz_fonte_amigo"] = "processo:Discord.exe" if f in ("", SO_DISCORD) else f.replace("Tudo que toca em: ", "")
        cfg["voz_saida_cabo"] = self.var_cabo.get()
        cfg["voz_tts_motor"] = "gtts" if self.var_voz.get() == VOZ_RAPIDA else "xtts"
        cfg["voz_monitorar"] = bool(self.var_monitor.get())
        cfg["voz_legenda"] = bool(self.var_legenda.get())
        try:
            self.app.salvar_config()
        except OSError:
            pass

    def _mostrar_amostra(self) -> None:
        p = amostra_de_voz(self.app.config)
        if p.is_file():
            self.lbl_amostra.configure(text=f"Usando: {p}", fg=theme.TEXT_SOFT)
        else:
            self.lbl_amostra.configure(text="Nenhuma amostra ainda. Sem ela, a sua voz sai com a voz do Google.", fg=theme.WARNING)

    def _gravar_amostra(self) -> None:
        if self.modo is not None:
            messagebox.showinfo("Amostra da voz", "Pare a tradução da call antes de gravar.")
            return
        if not messagebox.askokcancel("Amostra da voz", TEXTO_AMOSTRA + "\n\nA gravação começa quando você clicar em OK e dura 20 segundos."):
            return
        self.btn_gravar.configure(state="disabled")

        def tarefa():
            import numpy as np
            import sounddevice as sd
            import soundfile as sf

            from voz import dispositivos

            taxa, segundos = 24000, 20
            nome = self.app.config.get("voz_microfone") or ""
            idx = dispositivos.indice_sd(nome, entrada=True) if nome else None
            try:
                audio = sd.rec(taxa * segundos, samplerate=taxa, channels=1, dtype="float32", device=idx,
                               extra_settings=dispositivos.configuracao_wasapi() if idx is not None else None)
                for falta in range(segundos, 0, -1):
                    self.app.root.after(0, self.lbl_amostra.configure, {"text": f"Gravando... {falta} s", "fg": theme.ACCENT})
                    sd.sleep(1000)
                sd.wait()
                audio = audio[:, 0]
                if float(np.sqrt(np.mean(audio ** 2))) < 0.003:
                    raise RuntimeError("não chegou som do microfone")
                audio *= 0.9 / max(1e-6, float(np.max(np.abs(audio))))
                if VOICE_SAMPLE_FILE.exists():
                    VOICE_SAMPLE_FILE.replace(VOICE_SAMPLE_FILE.with_name("minha_voz_anterior.wav"))
                sf.write(str(VOICE_SAMPLE_FILE), audio, taxa)
                self.app.config["voice_sample"] = str(VOICE_SAMPLE_FILE)
                self.app.salvar_config()
                self.app.root.after(0, self._mostrar_amostra)
            except Exception as erro:
                self.app.root.after(0, self.lbl_amostra.configure, {"text": f"A gravação falhou: {erro}", "fg": theme.DANGER})
            finally:
                self.app.root.after(0, lambda: self.btn_gravar.configure(state="normal"))

        threading.Thread(target=tarefa, daemon=True).start()

    def _escolher_amostra(self) -> None:
        caminho = filedialog.askopenfilename(title="Gravação da sua voz", filetypes=[("Áudio", "*.wav *.flac *.mp3 *.ogg"), ("Todos", "*.*")])
        if caminho:
            self.app.config["voice_sample"] = str(Path(caminho))
            self.app.salvar_config()
            self._mostrar_amostra()

    def alternar(self) -> None:
        if self.modo is not None:
            self.parar()
            return
        self._salvar()
        from voz.conversa import ModoConversa

        self.modo = ModoConversa(lambda ev: self.app.root.after(0, self._evento, ev))
        self.modo.iniciar()
        self.btn.configure(text="Parar tradução", cor=theme.DANGER_BG, cor_hover=theme.DANGER_HOVER)
        if self.var_legenda.get():
            from overlay import TelaOverlay

            sw = self.app.root.winfo_screenwidth()
            self.overlay = TelaOverlay((int(sw * 0.2), 40, int(sw * 0.8), 170), master=self.app.root,
                                       texto_inicial="Carregando a tradução da call...", alpha=float(self.app.config.get("overlay_alpha", 0.88)))

    def parar(self) -> None:
        if self.modo is not None:
            self.modo.parar()
            self.modo = None
        if self.overlay is not None:
            try:
                self.overlay.destruir()
            except Exception:
                pass
            self.overlay = None
        self.btn.configure(text="Iniciar tradução da call", cor=theme.ACCENT_DARK, cor_hover=theme.ACCENT_HOVER)
        self.status.configure(text="Parado.", fg=theme.MUTED)

    def _evento(self, ev) -> None:
        if ev.tipo == "status":
            self.status.configure(text=ev.texto, fg=theme.TEXT_SOFT)
            if self.overlay is not None and (self.modo is None or not self.modo.pronto.is_set()):
                self.overlay.atualizar_texto(ev.texto)
        elif ev.tipo == "erro":
            self._escrever([("Aviso  ", "erro"), (ev.texto + "\n", "erro")])
        elif ev.tipo in ("amigo", "eu"):
            extra = ev.extra or {}
            quem = "AMIGO" if ev.tipo == "amigo" else "VOCÊ"
            detalhes = "  ·  ".join(x for x in (extra.get("idioma", ""), f"{extra['segundos']}s" if extra.get("segundos") else "") if x)
            self._escrever([
                (f"{quem}{'  ·  ' + detalhes if detalhes else ''}\n", f"quem_{ev.tipo}"),
                (ev.original + "\n", "orig"),
                (ev.texto + "\n", "trad"),
            ])
            if ev.tipo == "amigo":
                self.status.configure(text="Ouvindo...", fg=theme.TEXT_SOFT)
            if self.overlay is not None:
                self.overlay.atualizar_texto(("Amigo: " if ev.tipo == "amigo" else "Você: ") + ev.texto)

    def _escrever(self, partes) -> None:
        self.log.configure(state="normal")
        for texto, tag in partes:
            self.log.insert("end", texto, tag)
        self.log.see("end")
        self.log.configure(state="disabled")

    def _limpar(self) -> None:
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")

    def _animar(self) -> None:
        m = self.modo
        self.nivel_mic.definir(min(1.0, m.nivel_mic * 12) if m else 0)
        self.nivel_amigo.definir(min(1.0, m.nivel_amigo * 12) if m else 0)
        self.app.root.after(80, self._animar)
