from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
import os
import re
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from PIL import Image

import gemini
from config import DATA_DIR, MODELOS_VISAO, carregar_config

PERFIS_DIR = DATA_DIR / "jogos_tela"

_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "textos": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "tipo": {"type": "STRING", "enum": ["fala", "narracao", "missao", "menu", "item", "outro"]},
                    "falante": {"type": "STRING"},
                    "original": {"type": "STRING"},
                    "traducao": {"type": "STRING"},
                },
                "required": ["tipo", "original", "traducao"],
            },
        }
    },
    "required": ["textos"],
}


@dataclass
class Texto:
    tipo: str
    original: str
    traducao: str
    falante: str = ""
    falante_pt: str = ""


@dataclass
class Resultado:
    textos: list[Texto] = field(default_factory=list)
    modelo: str = ""
    segundos: float = 0.0
    erro: str = ""
    do_cache: bool = False


class PerfilJogo:
    def __init__(self, nome: str):
        self.nome = nome.strip() or "jogo"
        PERFIS_DIR.mkdir(parents=True, exist_ok=True)
        self.arquivo = PERFIS_DIR / (re.sub(r"[^\w\-. ]+", "_", self.nome) + ".json")
        self.glossario: dict[str, str] = {}
        self.notas = ""
        self.area: list[int] | None = None
        self.cache: dict[str, dict] = {}
        self.dicionario: dict[str, str] = {}
        self.historico: deque[tuple[str, str, str]] = deque(maxlen=8)
        self._lock = threading.Lock()
        try:
            d = json.loads(self.arquivo.read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):
            return
        self.glossario = dict(d.get("glossario") or {})
        self.notas = d.get("notas") or ""
        self.area = d.get("area") or None
        self.cache = dict(d.get("cache") or {})
        self.dicionario = dict(d.get("dicionario") or {})

    def salvar(self) -> None:
        with self._lock:
            dados = {
                "jogo": self.nome, "area": self.area, "glossario": self.glossario, "notas": self.notas,
                "dicionario": self.dicionario, "cache": dict(list(self.cache.items())[-3000:]),
            }
        tmp = self.arquivo.with_suffix(".tmp")
        tmp.write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.arquivo)

    def exportar_dicionario(self, caminho: str | Path) -> int:
        caminho = Path(caminho)
        with self._lock:
            itens = sorted(self.dicionario.items())
        if caminho.suffix.lower() in (".csv", ".tsv", ".txt"):
            sep = "," if caminho.suffix.lower() == ".csv" else "\t"
            with caminho.open("w", encoding="utf-8-sig", newline="") as f:
                w = csv.writer(f, delimiter=sep)
                w.writerow(["japones", "portugues"])
                w.writerows(itens)
        else:
            caminho.write_text(json.dumps(dict(itens), ensure_ascii=False, indent=1), encoding="utf-8")
        return len(itens)

    def importar_dicionario(self, caminho: str | Path, substituir: bool = True) -> int:
        from tela.menus import normalizar

        pares = ler_tabela(Path(caminho))
        n = 0
        with self._lock:
            for jp, pt in pares:
                chave = normalizar(jp)
                if chave and pt and (substituir or chave not in self.dicionario):
                    self.dicionario[chave] = pt
                    n += 1
        self.salvar()
        return n


def ler_tabela(caminho: Path) -> list[tuple[str, str]]:
    """Aceita JSON ({jp: pt} ou lista de {jp, pt}), CSV/TSV com duas colunas ou linhas "jp = pt"."""
    texto = caminho.read_text(encoding="utf-8-sig")
    if caminho.suffix.lower() == ".json":
        dados = json.loads(texto)
        if isinstance(dados, dict):
            return [(str(k), str(v)) for k, v in dados.items()]
        pares = []
        for item in dados:
            if isinstance(item, dict):
                jp = item.get("jp") or item.get("ja") or item.get("original") or ""
                pt = item.get("pt") or item.get("traducao") or item.get("en") or ""
                pares.append((str(jp), str(pt)))
            elif isinstance(item, (list, tuple)) and len(item) >= 2:
                pares.append((str(item[0]), str(item[1])))
        return pares
    pares = []
    if "=" in texto and "\t" not in texto and texto.count("=") >= texto.count(","):
        for linha in texto.splitlines():
            if "=" in linha:
                jp, pt = linha.split("=", 1)
                pares.append((jp.strip(), pt.strip()))
        return pares
    sep = "\t" if texto.count("\t") > texto.count(",") else ","
    for linha in csv.reader(io.StringIO(texto), delimiter=sep):
        if len(linha) >= 2 and linha[0].strip() and linha[0].strip().lower() not in ("japones", "jp", "original"):
            pares.append((linha[0].strip(), linha[1].strip()))
    return pares


def listar_perfis() -> list[str]:
    nomes = []
    for f in sorted(PERFIS_DIR.glob("*.json")):
        try:
            nomes.append(json.loads(f.read_text(encoding="utf-8")).get("jogo") or f.stem)
        except Exception:
            pass
    return nomes


def _jpeg_b64(img: Image.Image, max_lado: int) -> tuple[str, str]:
    img = img.convert("RGB")
    w, h = img.size
    escala = min(1.0, max_lado / max(w, h))
    if escala < 1.0:
        img = img.resize((int(w * escala), int(h * escala)), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=88)
    dados = buf.getvalue()
    return base64.b64encode(dados).decode("ascii"), hashlib.md5(dados).hexdigest()


def assinatura(img: Image.Image) -> bytes:
    return img.convert("L").resize((96, 32), Image.Resampling.BILINEAR).tobytes()


def diferenca(a: bytes | None, b: bytes | None) -> float:
    if not a or not b or len(a) != len(b):
        return 255.0
    return sum(abs(x - y) for x, y in zip(a, b)) / len(a)


def _prompt(perfil: PerfilJogo, modo: str, cfg: dict[str, Any]) -> str:
    gloss = "\n".join(f"- {k} = {v}" for k, v in perfil.glossario.items()) or "(vazio)"
    ctx = "\n".join(f"- {f or '?'}: {o} => {t}" for f, o, t in list(perfil.historico)[-int(cfg.get("tela_contexto", 5)):]) or "(nenhuma)"
    if modo == "dialogo":
        tarefa = (
            "A imagem é a caixa de diálogo de um jogo. Leia só a fala atual e o nome de quem fala, se houver "
            "a plaquinha de nome. Ignore botões, ícones e a seta de avançar. Sem fala legível, devolva a lista vazia."
        )
    else:
        tarefa = (
            "A imagem é a tela inteira de um jogo. Leia todos os textos em japonês que importam para o jogador: "
            "diálogo, missões, menus, nomes de itens, descrições e avisos. Um item por bloco de texto, de cima para "
            "baixo. Ignore números soltos e o que já estiver em português ou inglês."
        )
    notas = f"Notas sobre o jogo:\n{perfil.notas}\n" if perfil.notas.strip() else ""
    return f"""Você localiza jogos japoneses para português do Brasil. Jogo: "{perfil.nome}".
{tarefa}

Para cada texto:
- "original": o japonês exatamente como está, sem repetir o furigana.
- "traducao": adaptação para PT-BR natural, como numa localização oficial. Mantenha a personalidade de quem fala
  (formal, fofa, arrogante, militar...) e troque expressões japonesas por equivalentes que soem naturais.
  Menus e missões: curto e claro, do jeito que os jogos em português escrevem.
- "falante": o nome da plaquinha, como aparece na tela.
- Use as grafias do glossário. Nomes que não estão nele: romanize (Hepburn) sem inventar.

Glossário:
{gloss}
{notas}Falas anteriores (só contexto):
{ctx}"""


def traduzir(img: Image.Image, perfil: PerfilJogo, modo: str = "dialogo") -> Resultado:
    cfg = carregar_config()
    b64, chave = _jpeg_b64(img, int(cfg.get("tela_max_lado", 1600 if modo == "tela" else 1280)))
    chave = f"{modo}:{chave}"
    if chave in perfil.cache:
        c = perfil.cache[chave]
        return Resultado([Texto(**t) for t in c["textos"]], c.get("modelo", ""), 0.0, do_cache=True)
    partes = [{"text": _prompt(perfil, modo, cfg)}, {"inline_data": {"mime_type": "image/jpeg", "data": b64}}]
    t0 = time.time()
    try:
        dados, modelo = gemini.gerar_json(partes, cfg.get("tela_models") or MODELOS_VISAO, _SCHEMA,
                                          timeout=float(cfg.get("tela_timeout", 12)), cfg=cfg)
    except gemini.ErroGemini as erro:
        return Resultado(erro=str(erro))
    except ValueError:
        return Resultado(erro="resposta inválida do Gemini")
    textos = []
    for it in dados.get("textos") or []:
        orig, trad = (it.get("original") or "").strip(), (it.get("traducao") or "").strip()
        if orig and trad:
            fal = (it.get("falante") or "").strip()
            textos.append(Texto(it.get("tipo") or "outro", orig, trad, fal, perfil.glossario.get(fal, fal)))
    if textos:
        with perfil._lock:
            perfil.cache[chave] = {"modelo": modelo, "textos": [t.__dict__ for t in textos]}
            for t in textos:
                if t.tipo in ("fala", "narracao"):
                    perfil.historico.append((t.falante_pt, t.original, t.traducao))
        threading.Thread(target=perfil.salvar, daemon=True).start()
    return Resultado(textos, modelo, round(time.time() - t0, 1))
