from __future__ import annotations

import os
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

from config import salvar_config
from ui import theme
from ui.components import CollapsibleSection, GlassCard, LevelMeter, ScrollableFrame, check, combo, entry, field_label, font, hint, page_header, primary_button, secondary_button

ENGINES = [
    ("*.xp3", "KiriKiri"),
    ("Scene.pck", "SiglusEngine"),
    ("Gameexe.dat", "SiglusEngine"),
    ("*.rpa", "Ren'Py"),
    ("UnityPlayer.dll", "Unity"),
    ("*.arc", "BGI / Ethornell"),
    ("arc.nsa", "NScripter"),
    ("*.ypf", "YU-RIS"),
    ("*.cpz", "CatSystem2"),
]

CATEGORIAS = {
    "japones": "ainda com japonês",
    "nome_na_fala": "com o nome do personagem dentro da fala",
    "longas": "longas demais para a caixa de texto",
    "pendentes": "sem tradução",
    "recusadas": "recusadas pelo filtro do Gemini (ficam em japonês)",
}


def detectar_engine(pasta: Path) -> str:
    if list(pasta.glob("*.pfs")):
        return "Artemis"
    for padrao, nome in ENGINES:
        if list(pasta.glob(padrao)):
            return nome
    return ""


class VisualNovelPage:
    def __init__(self, parent: tk.Widget, app):
        self.app = app
        self.frame = tk.Frame(parent, bg=theme.BG)
        scroll = ScrollableFrame(self.frame)
        scroll.pack(fill="both", expand=True)
        page_header(scroll.content, "Visual Novel", "Traduza o jogo inteiro de uma vez e jogue em português, ou leia o texto ao vivo direto do jogo.")
        self._montar_patch(scroll.content)
        self._montar_hook(scroll.content)

    def _ui(self, fn, *args) -> None:
        try:
            self.app.root.after(0, lambda: fn(*args))
        except Exception:
            pass

    def _montar_patch(self, parent: tk.Widget) -> None:
        self._jogo = None
        self._proj = None
        self._parar = threading.Event()
        self._ocupado = False
        self._inicio = (0.0, 0)

        card = GlassCard(parent, "Traduzir o jogo inteiro (patch em PT-BR)", icone="")
        card.pack(fill="x", padx=28, pady=(0, 12))
        body = card.inner
        hint(body, "O app extrai o roteiro, o Gemini adapta cena por cena e no fim gera um arquivo de patch na pasta do jogo. "
                   "Os arquivos originais não são alterados: removendo o patch, o jogo volta ao japonês. Engine suportada: Artemis (.pfs).")

        field_label(body, "Pasta do jogo")
        linha = tk.Frame(body, bg=theme.CARD)
        linha.pack(fill="x")
        self.var_pasta = tk.StringVar(value=str(self.app.config.get("vn_patch_pasta") or ""))
        entry(linha, self.var_pasta, width=40).pack_configure(side="left", fill="x", expand=True)
        secondary_button(linha, "Escolher...", self._escolher, icone="").pack(side="left", padx=(8, 0))

        b1 = tk.Frame(body, bg=theme.CARD)
        b1.pack(fill="x", pady=(12, 0))
        secondary_button(b1, "1. Extrair roteiro", lambda: self._rodar(self._extrair)).pack(side="left", fill="x", expand=True)
        secondary_button(b1, "2. Sugerir nomes", lambda: self._rodar(self._nomes)).pack(side="left", fill="x", expand=True, padx=6)
        secondary_button(b1, "Editar glossário", self._abrir_glossario).pack(side="left", fill="x", expand=True)

        b2 = tk.Frame(body, bg=theme.CARD)
        b2.pack(fill="x", pady=(6, 0))
        primary_button(b2, "3. Traduzir (continua de onde parou)", lambda: self._rodar(self._traduzir), icone="").pack(side="left", fill="x", expand=True)
        secondary_button(b2, "Parar", self._parar.set).pack(side="left", padx=(6, 0))

        b3 = tk.Frame(body, bg=theme.CARD)
        b3.pack(fill="x", pady=(6, 0))
        secondary_button(b3, "Revisar", lambda: self._rodar(self._revisar), icone="").pack(side="left", fill="x", expand=True)
        primary_button(b3, "4. Aplicar patch no jogo", lambda: self._rodar(self._aplicar), icone="").pack(side="left", fill="x", expand=True, padx=6)
        secondary_button(b3, "Remover patch", lambda: self._rodar(self._remover)).pack(side="left")

        self.barra = LevelMeter(body, theme.ACCENT)
        self.barra.pack(fill="x", pady=(14, 0))
        self.status = tk.Label(body, text="", bg=theme.CARD, fg=theme.TEXT_SOFT, font=font(9), anchor="w", justify="left", wraplength=640)
        self.status.pack(fill="x", pady=(8, 0))

        opcoes = tk.Frame(body, bg=theme.CARD)
        opcoes.pack(fill="x", pady=(6, 0))
        self.var_continuar = tk.BooleanVar(value=bool(self.app.config.get("vn_patch_continuar", True)))
        check(opcoes, "Quando a cota grátis acabar, esperar e continuar sozinho (deixe o PC ligado)", self.var_continuar)
        larg = tk.Frame(opcoes, bg=theme.CARD)
        larg.pack(fill="x", pady=(8, 0))
        tk.Label(larg, text="Letras por linha na caixa do jogo:", bg=theme.CARD, fg=theme.TEXT_SOFT, font=font(9)).pack(side="left")
        self.var_largura = tk.StringVar(value=str(self.app.config.get("vn_patch_largura", 50)))
        entry(larg, self.var_largura, width=5).pack_configure(side="left", fill="none", padx=(6, 0))
        self.app.root.after(600, self.atualizar_status)

    def _msg(self, msg: str) -> None:
        self._ui(self.status.configure, text=msg)

    def _escolher(self) -> None:
        pasta = filedialog.askdirectory(title="Pasta da visual novel")
        if pasta:
            self.var_pasta.set(pasta)
            self._jogo = None
            self.atualizar_status()

    def _carregar(self):
        from vn_patch.artemis import JogoArtemis
        from vn_patch.lote import Projeto

        pasta = Path(self.var_pasta.get().strip())
        if not str(pasta) or not pasta.is_dir():
            raise RuntimeError("Escolha a pasta do jogo primeiro.")
        if self._jogo is None or self._jogo.pasta != pasta:
            engine = detectar_engine(pasta)
            if engine != "Artemis":
                outra = f"Essa pasta parece ser {engine}. " if engine else "Não reconheci a engine dessa pasta. "
                raise RuntimeError(outra + "O patch por enquanto só funciona na Artemis; use o modo ao vivo (hook) aqui embaixo.")
            self._jogo = JogoArtemis(pasta)
            self._proj = None
            if self.app.config.get("vn_patch_pasta") != str(pasta):
                self.app.config["vn_patch_pasta"] = str(pasta)
                salvar_config(self.app.config)
        if self._proj is None:
            self._proj = Projeto(self._jogo.base.stem)
        return self._jogo, self._proj

    def atualizar_status(self) -> None:
        if self._ocupado:
            return
        try:
            jogo, proj = self._carregar()
        except Exception as erro:
            if self.var_pasta.get().strip():
                self.status.configure(text=str(erro))
            return
        feitos, total = proj.progresso()
        self.barra.definir(feitos / total if total else 0)
        instalado = jogo._patch_existente is not None and (jogo.pasta / jogo.nome_patch).exists()
        if not total:
            self.status.configure(text=f"{jogo.base.name}: o roteiro ainda não foi extraído.")
            return
        self.status.configure(text=f"{jogo.base.name}: {feitos} de {total} falas traduzidas ({100 * feitos / total:.1f}%). "
                                   f"Patch {'instalado (' + jogo.nome_patch + ')' if instalado else 'não instalado'}.")

    def _rodar(self, fn) -> None:
        if self._ocupado:
            messagebox.showinfo("Visual Novel", "Já tem uma etapa rodando. Espere terminar ou clique em Parar.")
            return
        self._ocupado = True
        self._parar.clear()
        self.app.config["vn_patch_continuar"] = bool(self.var_continuar.get())

        def worker():
            try:
                jogo, proj = self._carregar()
                fn(jogo, proj)
            except Exception as erro:
                self._msg(f"Erro: {erro}")
            finally:
                self._ocupado = False

        threading.Thread(target=worker, daemon=True).start()

    def _extrair(self, jogo, proj) -> None:
        self._msg("Extraindo o roteiro...")
        proj.definir_falas(jogo.extrair())
        feitos, total = proj.progresso()
        self._msg(f"{total} falas extraídas ({feitos} já traduzidas). Agora clique em Sugerir nomes.")
        self._ui(self.barra.definir, feitos / total if total else 0)

    def _nomes(self, jogo, proj) -> None:
        from vn_patch.lote import sugerir_nomes

        if not proj.falas:
            raise RuntimeError("Extraia o roteiro primeiro.")
        self._msg("Pedindo ao Gemini os nomes dos personagens...")
        nomes = sugerir_nomes(proj, jogo.pasta.name, log=self._msg)
        exemplo = ", ".join(f"{k} = {v}" for k, v in list(nomes.items())[:5])
        self._msg(f"{len(nomes)} nomes no glossário ({exemplo}...). Confira em Editar glossário antes de traduzir.")

    def _progresso(self, feitos: int, total: int) -> None:
        self._ui(self.barra.definir, feitos / total if total else 0)
        t0, f0 = self._inicio
        ritmo = (feitos - f0) / max(1.0, time.time() - t0)
        if ritmo > 0 and feitos < total:
            falta = (total - feitos) / ritmo / 60
            self._msg(f"{feitos} de {total} falas ({100 * feitos / total:.1f}%). Faltam uns {falta:.0f} min se a cota durar.")

    def _traduzir(self, jogo, proj) -> None:
        from vn_patch.lote import SemCota, traduzir_projeto

        if not proj.falas:
            raise RuntimeError("Extraia o roteiro primeiro.")
        self._inicio = (time.time(), proj.progresso()[0])
        self._msg("Traduzindo...")
        try:
            n = traduzir_projeto(proj, jogo.pasta.name, parar=self._parar.is_set, log=self._msg, progresso=self._progresso,
                                 continuar_sozinho=bool(self.var_continuar.get()))
        except SemCota as e:
            self._msg(f"{e} O progresso está salvo; clique em Traduzir de novo depois.")
            return
        feitos, total = proj.progresso()
        fim = "Clique em Revisar e depois em Aplicar patch." if feitos == total else "Clique em Traduzir de novo para continuar."
        self._msg(f"{n} falas traduzidas agora. Total: {feitos} de {total}. {fim}")

    def _largura(self) -> int:
        try:
            return max(20, min(120, int(self.var_largura.get())))
        except ValueError:
            return 50

    def _revisar(self, jogo, proj) -> None:
        from vn_patch.lote import revisar

        if not proj.falas:
            raise RuntimeError("Extraia o roteiro primeiro.")
        achados = revisar(proj, self._largura())
        por_id = {f.id: f for f in proj.falas}
        linhas = []
        for cat, ids in achados.items():
            if ids and cat != "pendentes":
                linhas.append(f"== {len(ids)} falas {CATEGORIAS[cat]} ==\n")
                for i in ids[:400]:
                    f = por_id[i]
                    linhas.append(f"[{i}] {f.falante or '-'}\n  JP: {f.original}\n  PT: {proj.traducoes.get(i, '')}\n")
                linhas.append("\n")
        relatorio = proj.pasta / "revisao.txt"
        relatorio.write_text("".join(linhas) or "Nenhum problema encontrado.\n", encoding="utf-8")
        resumo = "\n".join(f"• {len(ids)} {CATEGORIAS[c]}" for c, ids in achados.items() if ids) or "Nenhum problema encontrado."
        self._ui(self._mostrar_revisao, resumo, achados, relatorio, proj)
        self._msg("Revisão pronta. O relatório completo está em revisao.txt.")

    def _mostrar_revisao(self, resumo: str, achados: dict, relatorio: Path, proj) -> None:
        from vn_patch.lote import corrigir_nomes

        messagebox.showinfo("Revisão", resumo)
        if achados["nome_na_fala"] and messagebox.askyesno(
                "Revisão", f"Tirar o nome do personagem do começo de {len(achados['nome_na_fala'])} falas? Não gasta cota."):
            self.status.configure(text=f"{corrigir_nomes(proj)} falas corrigidas.")
        if achados["japones"] and messagebox.askyesno(
                "Revisão", f"Refazer as {len(achados['japones'])} falas que ainda têm japonês na próxima tradução?\n"
                           "As versões atuais ficam guardadas."):
            self.status.configure(text=f"{proj.refazer(achados['japones'])} falas vão ser refeitas. Clique em Traduzir.")
        if achados["longas"]:
            self.status.configure(text=self.status.cget("text") + f" {len(achados['longas'])} falas longas: se cortarem no jogo, aumente as letras por linha.")
        if relatorio.stat().st_size > 40:
            os.startfile(relatorio)

    def _aplicar(self, jogo, proj) -> None:
        largura = self._largura()
        self.app.config["vn_patch_largura"] = largura
        salvar_config(self.app.config)
        self._msg("Gerando o patch...")
        destino, blocos, scripts = jogo.aplicar(proj.traducoes, proj.glossario.get("nomes", {}), largura=largura)
        self._msg(f"Patch instalado: {destino.name} ({blocos} falas em {scripts} roteiros). Feche e abra o jogo.")

    def _remover(self, jogo, proj) -> None:
        self._msg("Patch removido: o jogo voltou ao original." if jogo.remover_patch() else "Nenhum patch deste app nessa pasta.")

    def _abrir_glossario(self) -> None:
        try:
            _jogo, proj = self._carregar()
        except Exception as erro:
            messagebox.showinfo("Glossário", str(erro))
            return
        arq = proj.pasta / "glossario.json"
        if not arq.exists():
            proj.salvar_glossario()
        os.startfile(arq)

    def _montar_hook(self, parent: tk.Widget) -> None:
        self.sessao = None
        self.overlay = None
        self._janelas = []
        self._keys_lista: list[tuple] = []
        self._refresh_agendado = False

        card = GlassCard(parent, "Ao vivo: texto direto do jogo (hook)", icone="")
        card.pack(fill="x", padx=28, pady=(0, 12))
        body = card.inner
        hint(body, "Para engines que o patch ainda não cobre. Lê o texto exato que o jogo desenha e traduz na hora. "
                   "Não use em jogo online. Engine sem suporte nenhum? A página Jogos (tela) lê qualquer coisa pela tela.")

        field_label(body, "1. Abra o jogo e escolha a janela dele")
        linha = tk.Frame(body, bg=theme.CARD)
        linha.pack(fill="x")
        self.var_janela = tk.StringVar()
        self.combo_janela = combo(linha, self.var_janela, [])
        self.combo_janela.pack_configure(side="left", fill="x", expand=True)
        secondary_button(linha, "Atualizar", self.atualizar_janelas, icone="").pack(side="left", padx=(8, 0))

        botoes = tk.Frame(body, bg=theme.CARD)
        botoes.pack(fill="x", pady=(10, 4))
        primary_button(botoes, "Conectar ao jogo", self.conectar, icone="").pack(side="left", fill="x", expand=True)
        secondary_button(botoes, "Desconectar", self.desconectar).pack(side="left", padx=(8, 0))

        field_label(body, "2. Avance uma fala no jogo e escolha a linha que mostra o diálogo")
        self.lista = tk.Listbox(
            body, height=7, bg=theme.FIELD, fg=theme.TEXT, selectbackground=theme.ACCENT_DARK,
            highlightthickness=1, highlightbackground=theme.BORDER_SOFT, relief="flat",
            font=font(10), activestyle="none", exportselection=False,
        )
        self.lista.pack(fill="x", pady=(2, 6))
        self.lista.bind("<<ListboxSelect>>", self._linha_clicada)

        self.var_embed = tk.BooleanVar(value=False)
        self.var_overlay = tk.BooleanVar(value=bool(self.app.config.get("vn_hook_overlay", True)))
        check(body, "Traduzir dentro do jogo (quando a linha permitir)", self.var_embed).configure(command=self._embed_mudou)
        check(body, "Mostrar legenda flutuante", self.var_overlay).configure(command=self._overlay_mudou)

        gl = CollapsibleSection(body, "Glossário de nomes deste jogo", start_open=False)
        gl.pack(fill="x", pady=(8, 0))
        rowg = tk.Frame(gl.body, bg=theme.CARD)
        rowg.pack(fill="x")
        self.var_gl_orig = tk.StringVar()
        self.var_gl_trad = tk.StringVar()
        for rotulo, var in (("Original (ex.: 銀音)", self.var_gl_orig), ("Como traduzir (ex.: Shirone)", self.var_gl_trad)):
            col = tk.Frame(rowg, bg=theme.CARD)
            col.pack(side="left", fill="x", expand=True, padx=(0, 8))
            field_label(col, rotulo)
            entry(col, var, width=18)
        secondary_button(gl.body, "Adicionar ao glossário", self._add_glossario).pack(fill="x", pady=(8, 0))

        self.hook_status = tk.Label(body, text="Desconectado.", bg=theme.CARD, fg=theme.MUTED, font=font(9), anchor="w", justify="left", wraplength=640)
        self.hook_status.pack(fill="x", pady=(10, 0))
        self.ultima_label = tk.Label(body, text="", bg=theme.CARD, fg=theme.TEXT_SOFT, font=font(10), anchor="w", justify="left", wraplength=640)
        self.ultima_label.pack(fill="x", pady=(6, 0))
        self.app.root.after(400, self.atualizar_janelas)

    def _set_hook_status(self, msg: str) -> None:
        self.hook_status.configure(text=msg)

    def atualizar_janelas(self) -> None:
        try:
            from vn_hook.sessao import listar_janelas

            self._janelas = listar_janelas()
        except Exception as erro:
            self._set_hook_status(f"Não consegui listar as janelas: {erro}")
            return
        valores = [j.rotulo() for j in self._janelas]
        self.combo_janela.configure(values=valores)
        if valores and self.var_janela.get() not in valores:
            self.var_janela.set(valores[0])

    def _janela_escolhida(self):
        for j in self._janelas:
            if j.rotulo() == self.var_janela.get():
                return j
        return None

    def conectar(self) -> None:
        janela = self._janela_escolhida()
        if janela is None:
            messagebox.showinfo("Visual Novel", "Abra o jogo, clique em Atualizar e escolha a janela dele.")
            return
        if not Path(__file__).resolve().parents[2].joinpath("vn_hook", "bin", "LunaHost64.dll").exists():
            messagebox.showinfo("Visual Novel", "Os arquivos do LunaHook não estão em vn_hook/bin. Rode o instalar.bat de novo e aceite baixar o LunaHook.")
            return
        if self.sessao is not None:
            self.desconectar()
        from vn_hook.sessao import SessaoHook

        self.sessao = SessaoHook(
            on_linhas=self._agendar_lista,
            on_traducao=lambda o, t: self._ui(self._mostrar_traducao, o, t),
            on_status=lambda m: self._ui(self._set_hook_status, m),
        )
        self._set_hook_status(f"Conectando a {janela.exe_nome}...")
        sessao = self.sessao

        def worker():
            try:
                sessao.conectar(janela)
                self._ui(self.var_embed.set, sessao.embed_ativo)
                self._ui(self._abrir_overlay)
            except Exception as erro:
                self._ui(self._set_hook_status, f"Não consegui conectar: {erro}")

        threading.Thread(target=worker, daemon=True).start()

    def desconectar(self) -> None:
        if self.sessao is not None:
            s = self.sessao
            self.sessao = None
            threading.Thread(target=s.desconectar, daemon=True).start()
        self._fechar_overlay()
        self.lista.delete(0, "end")
        self._keys_lista = []
        self._set_hook_status("Desconectado.")

    def _agendar_lista(self) -> None:
        if self._refresh_agendado:
            return
        self._refresh_agendado = True

        def run():
            self._refresh_agendado = False
            self._atualizar_lista()

        try:
            self.app.root.after(300, run)
        except Exception:
            self._refresh_agendado = False

    def _atualizar_lista(self) -> None:
        s = self.sessao
        if s is None:
            return
        linhas = sorted(s.linhas.values(), key=lambda l: (l.thread.key != s.selecionada, -l.contagem))
        self._keys_lista = [l.thread.key for l in linhas]
        self.lista.delete(0, "end")
        for l in linhas:
            ultimo = (l.textos[-1] if l.textos else "").replace("\n", " ")
            marca = "► " if l.thread.key == s.selecionada else "   "
            emb = " [no jogo]" if l.thread.embedable else ""
            self.lista.insert("end", f"{marca}{l.thread.name}{emb}  ({l.contagem})  |  {ultimo[:90]}")
        if s.selecionada in self._keys_lista:
            i = self._keys_lista.index(s.selecionada)
            self.lista.selection_clear(0, "end")
            self.lista.selection_set(i)

    def _linha_clicada(self, _event=None) -> None:
        if self.sessao is None:
            return
        sel = self.lista.curselection()
        if not sel or sel[0] >= len(self._keys_lista):
            return
        key = self._keys_lista[sel[0]]
        if key == self.sessao.selecionada:
            return
        s = self.sessao
        threading.Thread(target=s.selecionar, args=(key,), daemon=True).start()
        self.app.root.after(200, self._atualizar_lista)
        linha = s.linhas.get(key)
        if linha and linha.textos:
            s._fila_overlay.append(linha.textos[-1])
            s._evento_fila.set()

    def _embed_mudou(self) -> None:
        if self.sessao is not None:
            threading.Thread(target=self.sessao.definir_embed, args=(self.var_embed.get(),), daemon=True).start()

    def _overlay_mudou(self) -> None:
        self.app.config["vn_hook_overlay"] = bool(self.var_overlay.get())
        salvar_config(self.app.config)
        if self.var_overlay.get() and self.sessao is not None:
            self._abrir_overlay()
        else:
            self._fechar_overlay()

    def _add_glossario(self) -> None:
        o, t = self.var_gl_orig.get().strip(), self.var_gl_trad.get().strip()
        if not (o and t):
            return
        if self.sessao is None:
            messagebox.showinfo("Glossário", "Conecte ao jogo primeiro: o glossário é salvo por jogo.")
            return
        self.sessao.adicionar_glossario(o, t)
        self.var_gl_orig.set("")
        self.var_gl_trad.set("")
        self._set_hook_status(f"Glossário: {o} = {t}")

    def _abrir_overlay(self) -> None:
        if not self.var_overlay.get() or self.overlay is not None or self.sessao is None or self.sessao.janela is None:
            return
        from overlay import TelaOverlay
        from vn_hook.sessao import retangulo_janela

        area = self.app.config.get("vn_hook_overlay_area")
        if not area:
            r = retangulo_janela(self.sessao.janela.hwnd)
            if r:
                l, t, rr, b = r
                h = max(110, int((b - t) * 0.18))
                area = (l + 20, b + 6, rr - 20, b + 6 + h)
                if area[3] > self.app.root.winfo_screenheight():
                    area = (l + 20, t + 30, rr - 20, t + 30 + h)
            else:
                area = (100, 60, 1100, 200)
        self.overlay = TelaOverlay(area, master=self.app.root, texto_inicial="Aguardando fala...", alpha=float(self.app.config.get("overlay_alpha", 0.88)))

    def _fechar_overlay(self) -> None:
        if self.overlay is None:
            return
        try:
            g = self.overlay.janela
            x, y, w, h = g.winfo_x(), g.winfo_y(), g.winfo_width(), g.winfo_height()
            if w > 50:
                self.app.config["vn_hook_overlay_area"] = [x, y, x + w, y + h]
                salvar_config(self.app.config)
        except Exception:
            pass
        self.overlay.destruir()
        self.overlay = None

    def _mostrar_traducao(self, original: str, trad: str) -> None:
        self.ultima_label.configure(text=f"{original}\n→ {trad}")
        if self.overlay is not None:
            self.overlay.atualizar_texto(trad or original)

    def refresh(self) -> None:
        self.atualizar_status()

    def parar(self) -> None:
        self._parar.set()
        if self.sessao is not None:
            self.desconectar()
