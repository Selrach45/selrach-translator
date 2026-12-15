from __future__ import annotations

import json
import re
import threading
import unicodedata
from dataclasses import dataclass

import numpy as np
from PIL import Image

import gemini
from config import MODELOS_RAPIDOS, carregar_config
from tela.visao import PerfilJogo

_JP = re.compile(r"[぀-ヿ㐀-鿿ｦ-ﾟ]")
_LEITOR = None
_LOCK_OCR = threading.Lock()

_SCHEMA = {
    "type": "OBJECT",
    "properties": {"itens": {"type": "ARRAY", "items": {
        "type": "OBJECT", "properties": {"jp": {"type": "STRING"}, "pt": {"type": "STRING"}}, "required": ["jp", "pt"]}}},
    "required": ["itens"],
}


@dataclass
class Rotulo:
    x1: int
    y1: int
    x2: int
    y2: int
    original: str
    traducao: str = ""


def normalizar(texto: str) -> str:
    t = unicodedata.normalize("NFKC", texto or "")
    return re.sub(r"\s+", "", t).strip("・:：")


def carregar_ocr(log=print):
    global _LEITOR
    with _LOCK_OCR:
        if _LEITOR is None:
            import easyocr
            import torch

            log("Carregando a leitura da tela (OCR)...")
            _LEITOR = easyocr.Reader(["ja", "en"], gpu=torch.cuda.is_available(), verbose=False)
            log("Aquecendo o OCR...")
            ruido = (np.random.default_rng(0).random((720, 1280, 3)) * 255).astype(np.uint8)
            _LEITOR.readtext(ruido)
    return _LEITOR


def ler(img: Image.Image, confianca_min: float = 0.35) -> list[Rotulo]:
    leitor = carregar_ocr()
    with _LOCK_OCR:
        res = leitor.readtext(np.array(img.convert("RGB")), paragraph=False)
    rotulos = []
    for caixa, texto, conf in res:
        if conf < confianca_min or not _JP.search(texto or ""):
            continue
        xs = [p[0] for p in caixa]
        ys = [p[1] for p in caixa]
        rotulos.append(Rotulo(int(min(xs)), int(min(ys)), int(max(xs)), int(max(ys)), texto.strip()))
    return _juntar_paragrafos(sorted(rotulos, key=lambda r: (r.y1, r.x1)))


def _juntar_paragrafos(rotulos: list[Rotulo]) -> list[Rotulo]:
    # linhas de um mesmo aviso viram um texto só; título grande e aba pequena ficam separados
    saida: list[Rotulo] = []
    for r in rotulos:
        alvo = None
        for a in reversed(saida[-6:]):
            h = max(1, a.y2 - a.y1)
            hr = max(1, r.y2 - r.y1)
            mesma_altura = abs(hr - h) < 0.25 * h
            logo_abaixo = -0.15 * h <= r.y1 - a.y2 < 0.45 * h
            alinhado = abs(r.x1 - a.x1) < 1.2 * h and r.x1 < a.x2
            if mesma_altura and logo_abaixo and alinhado:
                alvo = a
                break
        if alvo is not None:
            alvo.original += r.original
            alvo.x1, alvo.x2, alvo.y2 = min(alvo.x1, r.x1), max(alvo.x2, r.x2), r.y2
            continue
        saida.append(r)
    return saida


def traduzir_rotulos(rotulos: list[Rotulo], perfil: PerfilJogo) -> tuple[int, int, str]:
    """Preenche a tradução de cada rótulo. Devolve (do dicionário, novos, quem traduziu)."""
    dic = perfil.dicionario
    novos: list[str] = []
    for r in rotulos:
        chave = normalizar(r.original)
        if chave in dic:
            r.traducao = dic[chave]
        elif chave and chave not in novos:
            novos.append(chave)
    if not novos:
        return len(rotulos), 0, "dicionário"
    traduzidos, fonte = _traduzir_lote(novos, perfil)
    with perfil._lock:
        dic.update({k: v for k, v in traduzidos.items() if v})
    threading.Thread(target=perfil.salvar, daemon=True).start()
    for r in rotulos:
        if not r.traducao:
            r.traducao = dic.get(normalizar(r.original), "")
    return len(rotulos) - len(novos), len(traduzidos), fonte


def _traduzir_lote(textos: list[str], perfil: PerfilJogo) -> tuple[dict[str, str], str]:
    cfg = carregar_config()
    if cfg.get("tela_menus_motor", "gemini") == "gemini":
        gloss = "\n".join(f"- {k} = {v}" for k, v in perfil.glossario.items()) or "(vazio)"
        prompt = f"""Textos da interface do jogo "{perfil.nome}": menus, botões, abas, configurações e avisos.
Traduza cada um para português do Brasil como numa localização oficial: curto, claro e com os termos que jogadores
brasileiros usam (ex.: 画質 = Qualidade gráfica, ガチャ = Gacha, 適用 = Aplicar, 編成 = Formação).
Botões com 1 ou 2 palavras. Valores como 高/中/低 e オン/オフ viram Alto/Médio/Baixo e Ligado/Desligado.
Glossário (use estas grafias):
{gloss}

Textos:
{json.dumps(textos, ensure_ascii=False)}"""
        try:
            dados, modelo = gemini.gerar_json(prompt, cfg.get("tela_menus_models") or MODELOS_RAPIDOS, _SCHEMA,
                                              temperatura=0.2, timeout=12, cfg=cfg)
            itens = dados.get("itens") or []
            mapa = {normalizar(i.get("jp", "")): (i.get("pt") or "").strip() for i in itens}
            mesma_ordem = len(itens) == len(textos)
            # o modelo às vezes reescreve o japonês; nesse caso casa pela posição
            out = {t: mapa.get(t) or ((itens[i].get("pt") or "").strip() if mesma_ordem else "") for i, t in enumerate(textos)}
            if any(out.values()):
                return out, modelo
        except (gemini.ErroGemini, ValueError):
            pass
    from tradutor import traduzir_google_lote

    res = traduzir_google_lote(textos, "ja", "pt")
    return ({t: v for t, v in zip(textos, res)}, "google") if any(res) else ({}, "sem conexão")
