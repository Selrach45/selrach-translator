from __future__ import annotations

import json
import os
import re
import threading
import unicodedata
from collections import deque
from typing import Any

import gemini
from config import DATA_DIR, MODELOS_HOOK, carregar_config

CACHE_DIR = DATA_DIR / "vn_cache"

_TAG_RE = re.compile(r"\[[^\]]*\]|\{[^}]*\}|<[^>]*>|%[A-Za-z0-9]+;?|\\[A-Za-z]")
_KANA_RE = re.compile(r"[぀-ヿ]")


def _nome_arquivo(jogo: str) -> str:
    base = re.sub(r"[^\w\-. ]+", "_", jogo or "jogo", flags=re.UNICODE).strip() or "jogo"
    return base[:80] + ".json"


def limpar_texto_hook(texto: str) -> str:
    texto = (texto or "").replace("\r", "")
    texto = re.sub(r"[ \t　]+\n", "\n", texto)
    texto = re.sub(r"\n{3,}", "\n\n", texto)
    return texto.strip()


def texto_parece_dialogo(texto: str) -> bool:
    t = (texto or "").strip()
    if len(t) < 2 or len(t) > 1200:
        return False
    return bool(re.search(r"[A-Za-z぀-ヿ㐀-鿿가-힯]", t))


class TradutorVN:
    """Tradução fala a fala para o modo hook, com cache por jogo (a mesma fala nunca vai duas vezes para a API)."""

    def __init__(self, jogo: str):
        self.jogo = jogo
        self.arquivo = CACHE_DIR / _nome_arquivo(jogo)
        self._lock = threading.Lock()
        self._em_andamento: dict[str, threading.Event] = {}
        self._contexto: deque[tuple[str, str]] = deque(maxlen=8)
        self._salvar_timer: threading.Timer | None = None
        self.cache: dict[str, str] = {}
        self.glossario: dict[str, str] = {}
        self.ultimo_erro = ""
        self.ultimo_modelo = ""
        try:
            dados = json.loads(self.arquivo.read_text(encoding="utf-8"))
            self.cache = {o: t for o, t in (dados.get("traducoes") or {}).items() if t and not sobrou_japones(o, t)}
            self.glossario = dict(dados.get("glossario") or {})
        except (FileNotFoundError, ValueError):
            pass

    def salvar(self) -> None:
        with self._lock:
            dados = {"jogo": self.jogo, "glossario": self.glossario, "traducoes": self.cache}
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        tmp = self.arquivo.with_suffix(".tmp")
        tmp.write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.arquivo)

    def _agendar_salvar(self) -> None:
        if self._salvar_timer is not None:
            self._salvar_timer.cancel()
        self._salvar_timer = threading.Timer(3.0, self.salvar)
        self._salvar_timer.daemon = True
        self._salvar_timer.start()

    def traduzir(self, original: str, timeout: float = 20.0) -> str:
        original = limpar_texto_hook(original)
        if not texto_parece_dialogo(original):
            return ""
        with self._lock:
            if original in self.cache:
                trad = self.cache[original]
                self._registrar_contexto(original, trad)
                return trad
            evento = self._em_andamento.get(original)
            dono = evento is None
            if dono:
                evento = threading.Event()
                self._em_andamento[original] = evento
        if not dono:
            evento.wait(timeout)
            with self._lock:
                return self.cache.get(original, "")
        try:
            trad = self._traduzir_api(original, timeout)
            if trad:
                with self._lock:
                    self.cache[original] = trad
                    self._registrar_contexto(original, trad)
                self._agendar_salvar()
            return trad
        finally:
            with self._lock:
                self._em_andamento.pop(original, None)
            evento.set()

    def _registrar_contexto(self, original: str, trad: str) -> None:
        if not self._contexto or self._contexto[-1][0] != original:
            self._contexto.append((original, trad))

    def _prompt(self, original: str, cfg: dict[str, Any]) -> str:
        with self._lock:
            ctx = list(self._contexto)[-int(cfg.get("vn_translation_context_lines", 4) or 4):]
        contexto = "\n".join(f"- {o}  =>  {t}" for o, t in ctx) or "(começo da sessão)"
        gloss = {**{str(k): str(v) for k, v in (cfg.get("vn_name_glossary") or {}).items()}, **self.glossario}
        gloss_txt = "\n".join(f"- {k} = {v}" for k, v in gloss.items()) or "(nenhum)"
        return f"""Você traduz visual novels para português do Brasil. Traduza só a fala atual.

Falas anteriores (contexto para pronomes, tom e frases cortadas; não traduza de novo):
{contexto}

Glossário de nomes (use estas grafias):
{gloss_txt}

Regras:
- PT-BR natural, como uma legenda profissional de VN. Fiel ao sentido, sem resumir nem acrescentar.
- Mantenha 「」『』, reticências, hesitações e quebras de linha do original.
- Não mexa em marcações técnicas: [..], {{..}}, <..>, %..;, \\n.
- Personagem que fala de si pelo próprio nome (comum em japonês): use a primeira pessoa.
- Nomes em kanji fora do glossário: a leitura mais provável em romaji, sem inventar apelido.
- A fala pode ser só um pedaço de frase (o jogo quebra frases longas). Traduza o pedaço continuando a fala anterior; nunca devolva em japonês.
- Se já estiver em português, devolva igual.
- Responda só com a tradução.

Fala atual:
{original}"""

    def _traduzir_api(self, original: str, timeout: float) -> str:
        cfg = carregar_config()
        modelos = cfg.get("vn_hook_models") or MODELOS_HOOK
        prompt = self._prompt(original, cfg)
        try:
            trad, modelo = gemini.gerar(prompt, modelos, temperatura=0.2, timeout=min(20.0, timeout), cfg=cfg)
            trad = _pos_processar(original, trad)
            if sobrou_japones(original, trad):
                reforco = prompt + "\n\nA resposta anterior veio em japonês. Responda em português."
                trad, modelo = gemini.gerar(reforco, modelos, temperatura=0.2, timeout=min(20.0, timeout), cfg=cfg)
                trad = _pos_processar(original, trad)
            if trad and not sobrou_japones(original, trad):
                self.ultimo_erro, self.ultimo_modelo = "", modelo
                return trad
            erro = "voltou em japonês"
        except gemini.ErroGemini as e:
            erro = str(e)
        from tradutor import traduzir_google

        trad = traduzir_google(original, "ja" if _KANA_RE.search(original) else "auto", "pt")
        if trad:
            self.ultimo_modelo = "google"
            return trad
        self.ultimo_erro = erro[:300]
        return ""


def _pos_processar(original: str, trad: str) -> str:
    trad = re.sub(r"^```\w*\s*|\s*```$", "", (trad or "").strip()).strip()
    for abre, fecha in (("\"“", "\"”"), ("「", "」"), ("『", "』")):
        if len(trad) > 1 and trad[0] in abre and trad[-1] in fecha and original.strip()[:1] not in abre:
            trad = trad[1:-1].strip()
    return trad


def sobrou_japones(original: str, trad: str) -> bool:
    if not trad or not _KANA_RE.search(original):
        return False
    return len(_KANA_RE.findall(trad)) >= 2


def tags_preservadas(original: str, trad: str) -> bool:
    return sorted(_TAG_RE.findall(original)) == sorted(_TAG_RE.findall(trad))


def remover_acentos(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))


def quebrar_linhas(texto: str, max_chars: int) -> str:
    if max_chars <= 0:
        return texto
    saida = []
    for linha in texto.split("\n"):
        atual = ""
        for palavra in linha.split(" "):
            if atual and len(atual) + 1 + len(palavra) > max_chars:
                saida.append(atual)
                atual = palavra
            else:
                atual = f"{atual} {palavra}" if atual else palavra
        saida.append(atual)
    return "\n".join(saida)
