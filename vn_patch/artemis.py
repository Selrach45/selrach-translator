from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from vn_patch.artemis_pfs import ArquivoPfs, escrever_pfs
from vn_patch.lua_tabela import Tabela, lua_str, parse_script


MARCA = "tradutor_ptbr\\patch.txt"


@dataclass
class Fala:
    id: str  # "script|bloco", "script|bloco|p1" ou "script|bloco|sel0"
    arquivo: str
    tipo: str
    falante: str
    original: str
    nome_tela: str = ""


def _ordem_bloco(nome: str) -> int:
    m = re.search(r"(\d+)$", str(nome))
    return int(m.group(1)) if m else 0


def _texto_da_pagina(pg: Tabela) -> str:
    # o furigana fica na chave text= do txruby, então só as strings soltas formam a fala
    partes: list[str] = []
    for it in pg.posicionais:
        if isinstance(it, Tabela) and it.tag in ("rt2", "nrt"):
            partes.append("\n")
        elif isinstance(it, str):
            partes.append(it)
    return "".join(partes).strip("\n")


def _nome(pg: Tabela) -> str:
    n = pg.get("name")
    if isinstance(n, Tabela) and n.posicionais and isinstance(n.posicionais[0], str):
        return n.posicionais[0]
    return ""


def _nome_tela(pg: Tabela) -> str:
    # a engine mostra name[2] quando existe (getNameChar: z[2] or z[1])
    n = pg.get("name")
    if isinstance(n, Tabela) and n.posicionais:
        vis = n.posicionais[1] if len(n.posicionais) > 1 else n.posicionais[0]
        return vis if isinstance(vis, str) else ""
    return ""


class JogoArtemis:
    def __init__(self, pasta: str | Path):
        self.pasta = Path(pasta)
        pfs = sorted(p for p in self.pasta.glob("*.pfs") if p.is_file())
        if not pfs:
            raise FileNotFoundError(f"Nenhum .pfs em {self.pasta}")
        self.base = pfs[0]
        self.arquivos = [self.base] + sorted(
            (p for p in self.pasta.glob(self.base.name + ".[0-9][0-9][0-9]")), key=lambda p: p.suffix
        )
        self._scripts: dict[str, tuple[ArquivoPfs, str]] = {}
        self._patch_existente: Path | None = None
        for p in self.arquivos:
            arc = ArquivoPfs(p)
            if MARCA in arc:
                self._patch_existente = p
                continue
            for e in arc.entradas:
                if e.nome.lower().endswith(".ast") and e.nome.lower().startswith("script\\"):
                    self._scripts[e.nome] = (arc, e.nome)

    @property
    def nome_patch(self) -> str:
        # a engine lê .000, .001... em ordem; o patch fica no próximo número livre
        if self._patch_existente is not None:
            return self._patch_existente.name
        usados = {int(p.suffix[1:]) for p in self.arquivos if p.suffix[1:].isdigit()}
        n = max(usados) + 1 if usados else 0
        return f"{self.base.name}.{n:03d}"

    def scripts(self) -> list[str]:
        return sorted(self._scripts)

    def ler_script(self, nome: str) -> str:
        arc, n = self._scripts[nome]
        return arc.ler(n).decode("utf-8")

    def extrair(self) -> list[Fala]:
        falas: list[Fala] = []
        for nome in self.scripts():
            g = parse_script(self.ler_script(nome))
            ast = g.get("ast")
            if not isinstance(ast, Tabela):
                continue
            blocos = sorted((k for k, v in ast.chaves.items() if isinstance(v, Tabela)), key=_ordem_bloco)
            for bn in blocos:
                b = ast.chaves[bn]
                tx = b.get("text")
                if isinstance(tx, Tabela) and isinstance(tx.get("ja"), Tabela):
                    paginas = tx.get("ja").posicionais
                    for i, pg in enumerate(paginas):
                        if not isinstance(pg, Tabela):
                            continue
                        texto = _texto_da_pagina(pg)
                        if texto.strip():
                            sufixo = "" if len(paginas) == 1 else f"|p{i}"
                            falas.append(Fala(f"{nome}|{bn}{sufixo}", nome, "fala", _nome(pg), texto, _nome_tela(pg)))
                sel = b.get("select")
                if isinstance(sel, Tabela) and isinstance(sel.get("ja"), Tabela):
                    for i, op in enumerate(sel.get("ja").posicionais):
                        if isinstance(op, str) and op.strip():
                            falas.append(Fala(f"{nome}|{bn}|sel{i}", nome, "escolha", "", op))
        return falas

    def aplicar(
        self,
        traducoes: dict[str, str],
        nomes: dict[str, str],
        largura: int = 50,
        destino: Path | None = None,
    ) -> tuple[Path, int, int]:
        """Gera o patch e devolve (arquivo, falas trocadas, scripts alterados)."""
        alterados: dict[str, bytes] = {}
        total = 0
        for nome in self.scripts():
            fonte = self.ler_script(nome)
            g = parse_script(fonte)
            ast = g.get("ast")
            if not isinstance(ast, Tabela):
                continue
            trocas: list[tuple[int, int, str]] = []
            for bn, b in ast.chaves.items():
                if not isinstance(b, Tabela):
                    continue
                tx = b.get("text")
                if isinstance(tx, Tabela) and isinstance(tx.get("ja"), Tabela):
                    ja = tx.get("ja")
                    novas = []
                    mudou = False
                    for i, pg in enumerate(ja.posicionais):
                        sufixo = "" if len(ja.posicionais) == 1 else f"|p{i}"
                        trad = traducoes.get(f"{nome}|{bn}{sufixo}") if isinstance(pg, Tabela) else None
                        if trad:
                            novas.append(_pagina_traduzida(fonte, pg, trad, nomes, largura))
                            mudou = True
                        else:
                            novas.append(fonte[pg.inicio : pg.fim] if isinstance(pg, Tabela) else lua_str(str(pg)))
                    if mudou:
                        trocas.append((ja.inicio, ja.fim, "{\n" + "".join(f"\t\t\t\t{p},\n" for p in novas) + "\t\t\t}"))
                        total += 1
                sel = b.get("select")
                if isinstance(sel, Tabela) and isinstance(sel.get("ja"), Tabela):
                    ja = sel.get("ja")
                    ops = []
                    mudou = False
                    for i, op in enumerate(ja.posicionais):
                        t = traducoes.get(f"{nome}|{bn}|sel{i}")
                        if t and isinstance(op, str):
                            ops.append(lua_str(t.replace("\n", " ")))
                            mudou = True
                        else:
                            ops.append(lua_str(op) if isinstance(op, str) else fonte[op.inicio : op.fim])
                    if mudou:
                        trocas.append((ja.inicio, ja.fim, "{\n" + "".join(f"\t\t\t\t{o},\n" for o in ops) + "\t\t\t}"))
                        total += 1
            if trocas:
                novo = fonte
                for ini, fim, txt in sorted(trocas, reverse=True):
                    novo = novo[:ini] + txt + novo[fim:]
                parse_script(novo)
                alterados[nome] = novo.encode("utf-8")
        destino = destino or (self.pasta / self.nome_patch)
        if alterados:
            alterados[MARCA] = "Patch PT-BR gerado pelo Selrach Translator. Apague este .pfs para voltar ao original.\n".encode("utf-8")
            tmp = destino.with_name(destino.name + ".tmp")
            escrever_pfs(tmp, alterados)
            tmp.replace(destino)
            self._patch_existente = destino
        return destino, total, len(alterados) - (1 if alterados else 0)

    def remover_patch(self) -> bool:
        p = self._patch_existente
        if p is not None and p.exists():
            p.unlink()
            self._patch_existente = None
            return True
        return False


def quebrar(texto: str, largura: int) -> list[str]:
    linhas: list[str] = []
    for par in texto.split("\n"):
        atual = ""
        for palavra in par.split(" "):
            if not palavra:
                continue
            if atual and len(atual) + 1 + len(palavra) > largura:
                linhas.append(atual)
                atual = palavra
            else:
                atual = f"{atual} {palavra}" if atual else palavra
        linhas.append(atual)
    return [l for l in linhas if l] or [""]


def _pagina_traduzida(fonte: str, pg: Tabela, trad: str, nomes: dict[str, str], largura: int) -> str:
    itens: list[str] = []
    n = pg.get("name")
    if isinstance(n, Tabela) and n.posicionais and isinstance(n.posicionais[0], str):
        real = n.posicionais[0]
        vis = _nome_tela(pg) or real
        traduzido = nomes.get(vis, vis)
        # name[1] continua igual porque a engine usa para cor e voz; name[2] é o que aparece
        if traduzido != real or len(n.posicionais) > 1:
            itens.append("name = {" + lua_str(real) + ", " + lua_str(traduzido) + "}")
        else:
            itens.append("name = {" + lua_str(real) + "}")
    elif n is not None:
        itens.append("name = " + fonte[n.inicio : n.fim])
    abre = fecha = None
    for it in pg.posicionais:
        if isinstance(it, Tabela) and it.tag == "exfont":
            if "size" in it.chaves or len(it.chaves) > 0:
                abre = abre or fonte[it.inicio : it.fim]
            else:
                fecha = fonte[it.inicio : it.fim]
    if abre:
        itens.append(abre)
    for linha in quebrar(trad.strip(), largura):
        itens.append(lua_str(linha))
        itens.append('{"rt2"}')
    if abre:
        itens.append(fecha or '{"exfont"}')
    return "{\n" + "".join(f"\t\t\t\t\t{i},\n" for i in itens) + "\t\t\t\t}"
