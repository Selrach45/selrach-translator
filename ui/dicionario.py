from __future__ import annotations

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from ui import theme
from ui.components import entry, font, primary_button, secondary_button


class EditorDicionario:
    """Janela para revisar o dicionário de menus de um jogo."""

    def __init__(self, master: tk.Misc, perfil, ao_fechar=None):
        self.perfil = perfil
        self.ao_fechar = ao_fechar
        self.janela = tk.Toplevel(master)
        self.janela.title(f"Dicionário de menus: {perfil.nome}")
        self.janela.configure(bg=theme.BG)
        self.janela.geometry("820x600")
        self.janela.minsize(640, 420)
        self.janela.transient(master)
        theme.janela_escura(self.janela)
        self.janela.protocol("WM_DELETE_WINDOW", self.fechar)

        topo = tk.Frame(self.janela, bg=theme.BG)
        topo.pack(fill="x", padx=18, pady=(16, 8))
        tk.Label(topo, text="Buscar", bg=theme.BG, fg=theme.TEXT_SOFT, font=font(9, "bold")).pack(side="left")
        self.var_busca = tk.StringVar()
        e = entry(topo, self.var_busca, width=30)
        e.pack_configure(side="left", fill="x", expand=True, padx=(10, 10))
        self.lbl_total = tk.Label(topo, text="", bg=theme.BG, fg=theme.MUTED, font=font(9))
        self.lbl_total.pack(side="left")

        corpo = tk.Frame(self.janela, bg=theme.BG)
        corpo.pack(fill="both", expand=True, padx=18)
        self.lista = ttk.Treeview(corpo, columns=("jp", "pt"), show="headings", style="Glass.Treeview", selectmode="browse")
        self.lista.heading("jp", text="Japonês")
        self.lista.heading("pt", text="Português")
        self.lista.column("jp", width=320, anchor="w")
        self.lista.column("pt", width=420, anchor="w")
        barra = ttk.Scrollbar(corpo, orient="vertical", command=self.lista.yview, style="Glass.Vertical.TScrollbar")
        self.lista.configure(yscrollcommand=barra.set)
        self.lista.pack(side="left", fill="both", expand=True)
        barra.pack(side="right", fill="y")
        self.lista.bind("<<TreeviewSelect>>", self._selecionou)

        edicao = tk.Frame(self.janela, bg=theme.BG)
        edicao.pack(fill="x", padx=18, pady=(12, 0))
        edicao.grid_columnconfigure(0, weight=1)
        edicao.grid_columnconfigure(1, weight=1)
        self.var_jp = tk.StringVar()
        self.var_pt = tk.StringVar()
        for col, (rotulo, var) in enumerate((("Japonês", self.var_jp), ("Português", self.var_pt))):
            f = tk.Frame(edicao, bg=theme.BG)
            f.grid(row=0, column=col, sticky="ew", padx=(0, 8) if col == 0 else (8, 0))
            tk.Label(f, text=rotulo, bg=theme.BG, fg=theme.TEXT_SOFT, font=font(9, "bold")).pack(anchor="w", pady=(0, 4))
            entry(f, var)

        botoes = tk.Frame(self.janela, bg=theme.BG)
        botoes.pack(fill="x", padx=18, pady=14)
        primary_button(botoes, "Salvar", self.salvar_item, icone="").pack(side="left")
        secondary_button(botoes, "Apagar", self.apagar_item, icone="").pack(side="left", padx=(8, 0))
        secondary_button(botoes, "Fechar", self.fechar).pack(side="right")
        secondary_button(botoes, "Exportar...", self.exportar, icone="").pack(side="right", padx=(0, 8))
        secondary_button(botoes, "Importar...", self.importar, icone="").pack(side="right", padx=(0, 8))

        self.var_busca.trace_add("write", lambda *_: self.preencher())
        self.preencher()

    def preencher(self) -> None:
        busca = self.var_busca.get().strip().lower()
        self.lista.delete(*self.lista.get_children())
        itens = sorted(self.perfil.dicionario.items())
        mostrados = 0
        for jp, pt in itens:
            if busca and busca not in jp.lower() and busca not in pt.lower():
                continue
            self.lista.insert("", "end", iid=jp, values=(jp, pt))
            mostrados += 1
        total = len(itens)
        self.lbl_total.configure(text=f"{mostrados} de {total}" if busca else f"{total} textos")

    def _selecionou(self, _e=None) -> None:
        sel = self.lista.selection()
        if sel:
            self.var_jp.set(sel[0])
            self.var_pt.set(self.perfil.dicionario.get(sel[0], ""))

    def salvar_item(self) -> None:
        from tela.menus import normalizar

        jp, pt = normalizar(self.var_jp.get()), self.var_pt.get().strip()
        if not jp or not pt:
            return
        with self.perfil._lock:
            self.perfil.dicionario[jp] = pt
        self.perfil.salvar()
        self.preencher()
        if self.lista.exists(jp):
            self.lista.selection_set(jp)
            self.lista.see(jp)

    def apagar_item(self) -> None:
        sel = self.lista.selection()
        if not sel:
            return
        with self.perfil._lock:
            self.perfil.dicionario.pop(sel[0], None)
        self.perfil.salvar()
        self.var_jp.set("")
        self.var_pt.set("")
        self.preencher()

    def importar(self) -> None:
        caminho = filedialog.askopenfilename(
            parent=self.janela, title="Importar dicionário",
            filetypes=[("Tabelas", "*.json *.csv *.tsv *.txt"), ("Todos os arquivos", "*.*")],
        )
        if not caminho:
            return
        substituir = messagebox.askyesno(
            "Importar", "Quando um texto já estiver no dicionário, trocar pela versão do arquivo?", parent=self.janela)
        try:
            n = self.perfil.importar_dicionario(caminho, substituir=substituir)
        except Exception as erro:
            messagebox.showerror("Importar", f"Não consegui ler o arquivo:\n{erro}", parent=self.janela)
            return
        self.preencher()
        messagebox.showinfo("Importar", f"{n} textos importados.", parent=self.janela)

    def exportar(self) -> None:
        caminho = filedialog.asksaveasfilename(
            parent=self.janela, title="Exportar dicionário", defaultextension=".json",
            initialfile=f"{self.perfil.nome} - menus.json",
            filetypes=[("JSON", "*.json"), ("CSV", "*.csv"), ("TSV", "*.tsv")],
        )
        if caminho:
            n = self.perfil.exportar_dicionario(caminho)
            messagebox.showinfo("Exportar", f"{n} textos exportados.", parent=self.janela)

    def fechar(self) -> None:
        self.janela.destroy()
        if self.ao_fechar:
            self.ao_fechar()
