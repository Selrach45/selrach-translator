from __future__ import annotations

import hashlib
import os
import re
import uuid
from collections import deque
from pathlib import Path
from typing import Callable, Iterator

import numpy as np

import gemini
from config import DATA_DIR, MODELOS_RAPIDOS, TEMP_DIR, amostra_de_voz, carregar_config
from voz import GPU_LOCK

IDIOMA_NOME = {"pt": "português do Brasil", "en": "inglês", "ja": "japonês", "th": "tailandês"}
TAXA_VOZ = 24000


def reamostrar(audio: np.ndarray, de: int, para: int = 16000) -> np.ndarray:
    if de == para or len(audio) == 0:
        return np.asarray(audio, dtype=np.float32)
    from math import gcd

    from scipy.signal import resample_poly

    g = gcd(de, para)
    return resample_poly(audio, para // g, de // g).astype(np.float32)


class TradutorConversa:
    def __init__(self):
        self.historico: deque[tuple[str, str, str]] = deque(maxlen=8)
        self.ultimo_modelo = ""

    def traduzir(self, texto: str, origem: str, destino: str, quem: str) -> str:
        texto = (texto or "").strip()
        if not texto:
            return ""
        cfg = carregar_config()
        conversa = "\n".join(f"- {q}: {o} => {t}" for q, o, t in self.historico) or "(começo da conversa)"
        prompt = f"""Você é o intérprete de uma call de Discord entre amigos que estão jogando.
Traduza a fala de {quem} do {IDIOMA_NOME.get(origem, origem)} para o {IDIOMA_NOME.get(destino, destino)}.
Escreva como a pessoa falaria de verdade: informal, com as gírias e o tom dela, sem mudar nomes próprios.
O texto veio de reconhecimento de voz, então corrija só erros óbvios de transcrição.
Responda apenas com a frase traduzida, sem aspas e sem comentários.

Conversa até aqui:
{conversa}

Fala:
{texto}"""
        trad = ""
        try:
            trad, self.ultimo_modelo = gemini.gerar(prompt, cfg.get("voz_models") or MODELOS_RAPIDOS,
                                                    timeout=float(cfg.get("voz_timeout_traducao", 5.0)), cfg=cfg)
        except gemini.ErroGemini:
            from tradutor import traduzir_google

            trad = traduzir_google(texto, origem, destino)
            self.ultimo_modelo = "google"
        trad = trad.strip().strip('"“”')
        if trad:
            self.historico.append((quem, texto, trad))
        return trad


class Voz:
    def __init__(self):
        self.modelo = None
        self.latentes = None
        self.idiomas: list[str] = []

    @property
    def clonada(self) -> bool:
        return self.modelo is not None

    def carregar(self, log: Callable[[str], None] = print) -> None:
        cfg = carregar_config()
        if cfg.get("voz_tts_motor", "xtts") != "xtts" or self.modelo is not None:
            return
        amostra = amostra_de_voz(cfg)
        if not amostra.is_file():
            raise FileNotFoundError("grave uma amostra da sua voz na página Voz")
        os.environ.setdefault("COQUI_TOS_AGREED", "1")
        import torch

        carregar_torch = torch.load
        torch.load = lambda *a, **k: carregar_torch(*a, **{**k, "weights_only": False})
        from TTS.api import TTS

        import TTS.tts.models.xtts as xtts

        xtts.load_audio = _ler_audio
        log("Carregando a sua voz (XTTS). Na primeira vez baixa o modelo, ~1,9 GB...")
        with GPU_LOCK:
            api = TTS("tts_models/multilingual/multi-dataset/xtts_v2", gpu=torch.cuda.is_available() and cfg.get("usar_cuda", True))
            self.modelo = api.synthesizer.tts_model
            self.idiomas = list(getattr(api, "languages", []) or [])
            self.latentes = self._latentes(torch, amostra, log)
        log("Aquecendo a voz...")
        for _ in self.falar("Hello.", "en"):
            pass

    def _latentes(self, torch, amostra: Path, log):
        cache = DATA_DIR / f"voz_latentes_{hashlib.md5(amostra.read_bytes()).hexdigest()[:12]}.pt"
        if cache.exists():
            d = torch.load(cache, map_location=self.modelo.device)
            return d["gpt"], d["spk"]
        log("Analisando a sua voz (só na primeira vez)...")
        gpt, spk = self.modelo.get_conditioning_latents(audio_path=[str(amostra)])
        torch.save({"gpt": gpt, "spk": spk}, cache)
        return gpt, spk

    def falar(self, texto: str, idioma: str) -> Iterator[np.ndarray]:
        """Gera a fala em pedaços a 24 kHz; o primeiro sai em ~0,5 s e já pode ir tocando."""
        if self.modelo is not None and (idioma in self.idiomas or not self.idiomas):
            gerador = self.modelo.inference_stream(
                texto, idioma, self.latentes[0], self.latentes[1],
                stream_chunk_size=12, temperature=0.7, enable_text_splitting=False,
            )
            while True:
                with GPU_LOCK:
                    try:
                        pedaco = next(gerador)
                    except StopIteration:
                        return
                yield pedaco.detach().float().cpu().numpy().reshape(-1)
        else:
            yield self._gtts(texto, idioma)

    @staticmethod
    def _gtts(texto: str, idioma: str) -> np.ndarray:
        import soundfile as sf
        from gtts import gTTS

        arq = TEMP_DIR / f"gtts_{uuid.uuid4().hex[:8]}.mp3"
        gTTS(text=texto, lang=idioma, slow=False).save(str(arq))
        try:
            dados, taxa = sf.read(str(arq), dtype="float32")
        finally:
            arq.unlink(missing_ok=True)
        if dados.ndim > 1:
            dados = dados.mean(axis=1)
        return reamostrar(dados, int(taxa), TAXA_VOZ)


def _ler_audio(caminho, taxa: int):
    # lê a amostra com o soundfile; o torchaudio novo precisaria das DLLs do FFmpeg
    import soundfile as sf
    import torch

    dados, sr = sf.read(str(caminho), dtype="float32", always_2d=True)
    return torch.from_numpy(reamostrar(dados.mean(axis=1), int(sr), taxa)).unsqueeze(0).clamp(-1, 1)


def dividir_frases(texto: str, max_chars: int = 180) -> list[str]:
    partes = re.split(r"(?<=[.!?。！？])\s+", texto.strip())
    saida: list[str] = []
    for p in partes:
        while len(p) > max_chars:
            corte = p.rfind(",", 0, max_chars)
            corte = corte if corte > 40 else p.rfind(" ", 0, max_chars)
            corte = corte if corte > 0 else max_chars
            saida.append(p[: corte + 1].strip())
            p = p[corte + 1:].strip()
        if p:
            saida.append(p)
    return saida
