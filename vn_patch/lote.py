from __future__ import annotations

import json
import os
import re
import time
from dataclasses import asdict
from datetime import datetime
from typing import Any, Callable

import gemini
from config import DATA_DIR, MODELOS_ROTEIRO, carregar_config
from vn_patch.artemis import Fala, quebrar

PROJETOS_DIR = DATA_DIR / "vn_projetos"
_KANA = re.compile(r"[぀-ヿ]")

SemCota = gemini.SemCota


class Projeto:
    """Roteiro de um jogo em data/vn_projetos/<jogo>: falas.json, traducoes.json e glossario.json."""

    def __init__(self, nome: str):
        self.nome = nome
        self.pasta = PROJETOS_DIR / re.sub(r"[^\w\-. ]+", "_", nome)
        self.pasta.mkdir(parents=True, exist_ok=True)
        self.falas: list[Fala] = [Fala(**d) for d in self._ler("falas.json", [])]
        self.traducoes: dict[str, str] = dict(self._ler("traducoes.json", {}))
        self.glossario: dict[str, Any] = {"nomes": {}, "termos": {}, "notas": ""}
        self.glossario.update(self._ler("glossario.json", None) or {})

    def _ler(self, nome: str, padrao):
        try:
            return json.loads((self.pasta / nome).read_text(encoding="utf-8"))
        except FileNotFoundError:
            return padrao

    def _gravar(self, nome: str, dados) -> None:
        tmp = self.pasta / (nome + ".tmp")
        tmp.write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.pasta / nome)

    def definir_falas(self, falas: list[Fala]) -> None:
        self.falas = falas
        self._gravar("falas.json", [asdict(f) for f in falas])

    def salvar_traducoes(self) -> None:
        self._gravar("traducoes.json", self.traducoes)

    def salvar_glossario(self) -> None:
        self._gravar("glossario.json", self.glossario)

    @property
    def bloqueadas(self) -> set[str]:
        return set(self.glossario.get("bloqueadas", []))

    def progresso(self) -> tuple[int, int]:
        ids = {f.id for f in self.falas}
        return sum(1 for i in self.traducoes if i in ids), len(self.falas)

    def falantes(self) -> list[tuple[str, int]]:
        cont: dict[str, int] = {}
        for f in self.falas:
            for n in {f.falante, f.nome_tela}:
                if n:
                    cont[n] = cont.get(n, 0) + 1
        return sorted(cont.items(), key=lambda kv: -kv[1])

    def refazer(self, ids: list[str]) -> int:
        """Tira as traduções da lista para a próxima rodada refazer. As antigas ficam guardadas."""
        antigas = self._ler("traducoes_anteriores.json", {})
        n = 0
        for i in ids:
            if i in self.traducoes:
                antigas.setdefault(i, []).append(self.traducoes.pop(i))
                n += 1
        bloq = [b for b in self.glossario.get("bloqueadas", []) if b not in set(ids)]
        if len(bloq) != len(self.glossario.get("bloqueadas", [])):
            self.glossario["bloqueadas"] = bloq
            self.salvar_glossario()
        self._gravar("traducoes_anteriores.json", antigas)
        self.salvar_traducoes()
        return n


def _chamar(prompt: str, schema: dict, log: Callable[[str], None]) -> tuple[Any, str]:
    cfg = carregar_config()
    texto, modelo = gemini.gerar(prompt, cfg.get("vn_lote_models") or MODELOS_ROTEIRO, schema=schema, temperatura=0.7,
                                 timeout=600, rapido=False, esperar_minuto=True, log=log, cfg=cfg)
    return json.loads(texto), modelo


def sugerir_nomes(projeto: Projeto, titulo: str, log: Callable[[str], None] = print) -> dict[str, str]:
    falantes = [n for n, _ in projeto.falantes()]
    ja = projeto.glossario.get("nomes", {})
    faltando = [n for n in falantes if n not in ja]
    if not faltando:
        return ja
    amostra = "\n".join(f"{f.falante}: {f.original}" for f in projeto.falas[:400] if f.falante)[:12000]
    prompt = f"""Visual novel japonesa: "{titulo}".
Diga como cada nome de personagem (ou rótulo de quem fala) abaixo deve aparecer numa localização em português do Brasil.
- Nomes próprios japoneses: romanize em Hepburn, sem mácrons. Ex.: 虎鉄 -> Kotetsu.
- Rótulos genéricos (母親, 店長, コーチ, 女の子...): traduza (Mãe, Gerente, Treinador(a), Garota...).
- Letras e códigos (Ｋ子, Ｙ, Ａ美): letras normais mantendo o estilo (K-ko, Y, A-mi).
- Nomes que escondem quem fala (少年, ？？？, 謎の声): traduza o rótulo sem revelar a pessoa (Garoto, ???).
- Use a amostra de falas para decidir gênero e sentido quando precisar.
Já confirmados (respeite): {json.dumps(ja, ensure_ascii=False)}

Nomes:
{json.dumps(faltando, ensure_ascii=False)}

Amostra de falas:
{amostra}"""
    schema = {"type": "ARRAY", "items": {"type": "OBJECT", "properties": {"jp": {"type": "STRING"}, "pt": {"type": "STRING"}}, "required": ["jp", "pt"]}}
    itens, modelo = _chamar(prompt, schema, log)
    for item in itens:
        if item.get("jp") in faltando and item.get("pt"):
            ja[item["jp"]] = item["pt"].strip()
    projeto.glossario["nomes"] = ja
    projeto.salvar_glossario()
    log(f"{len(ja)} nomes no glossário ({modelo}).")
    return ja


def _prompt_lote(titulo: str, glossario: dict[str, Any], contexto: list[tuple[Fala, str]], lote: list[Fala]) -> str:
    nomes = glossario.get("nomes", {})
    termos = glossario.get("termos", {})
    notas = (glossario.get("notas") or "").strip()

    def rot(f: Fala) -> str:
        if f.tipo == "escolha":
            return "[ESCOLHA]"
        return nomes.get(f.falante, f.falante) if f.falante else "[NARRAÇÃO]"

    ctx = "\n".join(f"{rot(f)}: {f.original}\n   => {t}" for f, t in contexto) or "(começo do jogo)"
    linhas = "\n".join(f"{i + 1}. {rot(f)}: {f.original}" for i, f in enumerate(lote))
    return f"""Você localiza visual novels japonesas para português do Brasil. Jogo: "{titulo}".

O trabalho é adaptar, não traduzir palavra por palavra:
- Escreva como uma VN escrita em PT-BR: frases naturais, ritmo de fala de verdade, nada de estrutura japonesa engessada.
- Cada personagem mantém o seu jeito de falar (gírias, formalidade, manias). Seja consistente com as falas anteriores.
- Expressões, piadas e trocadilhos: troque por equivalentes que funcionem em português sem perder a intenção.
- Honoríficos (-san, -chan, -kun, senpai) e vocativos como 兄さん/お兄ちゃん: adapte de um jeito natural e consistente ("mano", "irmão", o nome). Não deixe sufixos japoneses.
- Quem fala de si pelo próprio nome: use a primeira pessoa quando soar natural.
- Interjeições e onomatopeias (えっ, はぁ, うぅ): equivalentes brasileiros (Hã?, Ah..., Ugh...).
- Narração: prosa fluida em português.
- Mantenha 「」 e 『』 quando o original tiver. …… vira "...".
- As quebras de linha do original não importam: escreva cada fala corrida (use \\n só entre frases realmente separadas).
- Não acrescente nada; adapte o sentido e o tom.
- [ESCOLHA] é uma opção de menu: curta e direta.
- O rótulo antes dos dois-pontos (nome ou [NARRAÇÃO]) é só informação. Nunca escreva o nome de quem fala dentro da tradução.

Nomes (use exatamente):
{json.dumps(nomes, ensure_ascii=False)}
Termos fixos:
{json.dumps(termos, ensure_ascii=False) if termos else "(nenhum)"}
{("Notas sobre personagens e estilo:" + chr(10) + notas) if notas else ""}

Falas anteriores, já adaptadas (só contexto, não repita):
{ctx}

Adapte cada fala numerada. Devolva um item para cada número, sem pular nenhum.
{linhas}"""


_SCHEMA_LOTE = {
    "type": "ARRAY",
    "items": {"type": "OBJECT", "properties": {"n": {"type": "INTEGER"}, "t": {"type": "STRING"}}, "required": ["n", "t"]},
}


def _sem_nome(f: Fala, t: str, nomes: dict[str, str]) -> str:
    # o modelo às vezes repete o rótulo "Nome:" no começo da fala
    for nome in {nomes.get(f.falante, ""), f.falante, nomes.get(f.nome_tela, ""), f.nome_tela}:
        if nome:
            m = re.match(rf"\s*{re.escape(nome)}\s*[:：]\s*", t)
            if m and len(t) > m.end():
                return t[m.end():]
    return t


def _validar(f: Fala, t: str, nomes: dict[str, str]) -> str:
    t = (t or "").strip()
    if not t or (_KANA.search(f.original) and len(_KANA.findall(t)) >= 2):
        return ""
    return _sem_nome(f, t.replace("\\n", "\n"), nomes)


def corrigir_nomes(projeto: Projeto) -> int:
    nomes = projeto.glossario.get("nomes", {})
    n = 0
    for f in projeto.falas:
        t = projeto.traducoes.get(f.id)
        if t and f.falante:
            novo = _sem_nome(f, t, nomes)
            if novo != t:
                projeto.traducoes[f.id] = novo
                n += 1
    if n:
        projeto.salvar_traducoes()
    return n


def _pid_vivo(pid: int) -> bool:
    import ctypes

    h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
    if not h:
        return False
    codigo = ctypes.c_ulong()
    ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(codigo))
    ctypes.windll.kernel32.CloseHandle(h)
    return codigo.value == 259


def traduzir_projeto(
    projeto: Projeto,
    titulo: str,
    max_falas_lote: int = 200,
    max_chars_lote: int = 9000,
    contexto_n: int = 12,
    limite_lotes: int | None = None,
    parar: Callable[[], bool] = lambda: False,
    log: Callable[[str], None] = print,
    progresso: Callable[[int, int], None] | None = None,
    continuar_sozinho: bool = False,
) -> int:
    """Traduz o que falta e devolve quantas falas novas saíram. Dá para parar e continuar depois."""
    trava = projeto.pasta / "traduzindo.lock"
    if trava.exists():
        try:
            pid = int(trava.read_text().strip() or 0)
        except ValueError:
            pid = 0
        if pid and pid != os.getpid() and _pid_vivo(pid):
            raise RuntimeError(f"Este jogo já está sendo traduzido por outro processo (pid {pid}).")
    trava.write_text(str(os.getpid()))
    try:
        return _traduzir(projeto, titulo, max_falas_lote, max_chars_lote, contexto_n, limite_lotes, parar, log, progresso, continuar_sozinho)
    finally:
        trava.unlink(missing_ok=True)


def _esperar_cota(volta_em: float, parar: Callable[[], bool], log: Callable[[str], None]) -> bool:
    log(f"A cota grátis acabou por hoje. O progresso está salvo e continuo sozinho às {datetime.fromtimestamp(volta_em):%H:%M}.")
    while time.time() < volta_em:
        if parar():
            return False
        time.sleep(5)
    return True


def _traduzir(projeto, titulo, max_falas_lote, max_chars_lote, contexto_n, limite_lotes, parar, log, progresso, continuar_sozinho) -> int:
    novas = lotes = i = 0
    falas = projeto.falas
    while i < len(falas):
        if parar():
            log("Parado. O progresso está salvo.")
            break
        bloqueadas = projeto.bloqueadas
        if falas[i].id in projeto.traducoes or falas[i].id in bloqueadas:
            i += 1
            continue
        # o lote começa na primeira fala pendente e não atravessa de um script (cena) para outro
        lote: list[Fala] = []
        chars = 0
        j = i
        while j < len(falas) and len(lote) < max_falas_lote and chars < max_chars_lote:
            f = falas[j]
            if lote and f.arquivo != lote[0].arquivo:
                break
            if f.id not in projeto.traducoes and f.id not in bloqueadas:
                lote.append(f)
                chars += len(f.original)
            j += 1
        contexto = [(f, projeto.traducoes[f.id]) for f in falas[max(0, i - 40):i] if f.id in projeto.traducoes][-contexto_n:]
        inicio = time.time()
        try:
            itens, modelo = _chamar(_prompt_lote(titulo, projeto.glossario, contexto, lote), _SCHEMA_LOTE, log)
        except gemini.SemCota as erro:
            if continuar_sozinho and _esperar_cota(erro.volta_em, parar, log):
                continue
            raise
        except gemini.Recusado as erro:
            bloq = projeto.glossario.setdefault("bloqueadas", [])
            bloq.extend(f.id for f in lote if f.id not in bloq)
            projeto.salvar_glossario()
            log(f"O Gemini recusou este trecho ({erro}): {len(lote)} falas de {lote[0].arquivo} ficam em japonês.")
            i = falas.index(lote[-1]) + 1
            continue
        except (gemini.ErroGemini, ValueError) as erro:
            if max_falas_lote > 10:
                log(f"O lote falhou ({erro}); tentando um lote menor...")
                max_falas_lote = max(10, max_falas_lote // 2)
                max_chars_lote = max(800, max_chars_lote // 2)
                continue
            raise
        ok = 0
        nomes = projeto.glossario.get("nomes", {})
        for it in itens if isinstance(itens, list) else []:
            n = it.get("n")
            if isinstance(n, int) and 1 <= n <= len(lote):
                t = _validar(lote[n - 1], it.get("t", ""), nomes)
                if t:
                    projeto.traducoes[lote[n - 1].id] = t
                    ok += 1
        novas += ok
        projeto.salvar_traducoes()
        feitos, total = projeto.progresso()
        log(f"{ok}/{len(lote)} falas em {time.time() - inicio:.0f}s ({modelo}). Total: {feitos}/{total} ({100 * feitos / max(1, total):.1f}%)")
        if progresso:
            progresso(feitos, total)
        if ok == 0:
            log(f"Nenhuma fala válida neste lote; pulando {lote[0].id}.")
            i = falas.index(lote[0]) + 1
        lotes += 1
        if limite_lotes and lotes >= limite_lotes:
            break
    return novas


def revisar(projeto: Projeto, largura: int = 50, max_linhas: int = 4) -> dict[str, list[str]]:
    """Procura problemas antes de aplicar o patch. Devolve {categoria: [ids]}."""
    nomes = projeto.glossario.get("nomes", {})
    bloqueadas = projeto.bloqueadas
    achados: dict[str, list[str]] = {"pendentes": [], "recusadas": [], "japones": [], "nome_na_fala": [], "longas": []}
    for f in projeto.falas:
        t = projeto.traducoes.get(f.id)
        if t is None:
            achados["recusadas" if f.id in bloqueadas else "pendentes"].append(f.id)
            continue
        if _KANA.search(f.original) and len(_KANA.findall(t)) >= 2:
            achados["japones"].append(f.id)
        if f.falante and _sem_nome(f, t, nomes) != t:
            achados["nome_na_fala"].append(f.id)
        if f.tipo == "fala" and len(quebrar(t, largura)) > max_linhas:
            achados["longas"].append(f.id)
    return achados
