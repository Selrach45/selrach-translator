from __future__ import annotations

import re

import requests

import gemini
from config import MODELOS_RAPIDOS, carregar_config

IDIOMAS_NOME = {"pt": "português do Brasil", "en": "inglês", "ja": "japonês", "th": "tailandês", "auto": "o idioma original"}
_GOOGLE = "https://translate.googleapis.com/translate_a/single"


def _limpar(texto: str | None) -> str:
    return re.sub(r"[ \t]+", " ", (texto or "")).strip()


def traduzir_google(texto: str, origem: str = "auto", destino: str = "pt") -> str:
    """Google Tradutor sem chave: é a reserva quando a cota do Gemini acaba."""
    texto = (texto or "").strip()
    if not texto or origem == destino:
        return texto
    try:
        r = requests.get(_GOOGLE, params={"client": "gtx", "sl": origem or "auto", "tl": destino, "dt": "t", "q": texto}, timeout=10)
        r.raise_for_status()
        return _limpar("".join(s[0] for s in r.json()[0] if s and s[0]))
    except (requests.RequestException, ValueError, IndexError, TypeError):
        return ""


def traduzir_google_lote(textos: list[str], origem: str = "auto", destino: str = "pt") -> list[str]:
    juntos = traduzir_google("\n".join(t.replace("\n", " ") for t in textos), origem, destino)
    partes = [p.strip() for p in juntos.split("\n")] if juntos else []
    if len(partes) == len(textos):
        return partes
    return [traduzir_google(t, origem, destino) for t in textos]


def traduzir(texto: str, origem: str = "auto", destino: str = "pt") -> tuple[str, str]:
    """Tradução de mensagem de chat. Devolve (tradução, quem traduziu)."""
    texto = (texto or "").strip()
    if not texto or origem == destino:
        return texto, ""
    cfg = carregar_config()
    prompt = f"""Traduza a mensagem abaixo de {IDIOMAS_NOME.get(origem, origem)} para {IDIOMAS_NOME.get(destino, destino)}.
É um chat informal entre amigos que jogam juntos. Mantenha o sentido exato, o tom e as quebras de linha;
use gíria só onde o original também tiver e não acrescente nada, nem emoji.
Responda apenas com a tradução.

{texto}"""
    try:
        trad, modelo = gemini.gerar(prompt, cfg.get("texto_models") or MODELOS_RAPIDOS, temperatura=0.2, timeout=10, cfg=cfg)
        return trad.strip(), modelo
    except gemini.ErroGemini:
        trad = traduzir_google(texto, origem, destino)
        return trad, "google" if trad else ""
