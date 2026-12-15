from __future__ import annotations

import re
import threading
import unicodedata
from typing import Callable

import numpy as np

from config import carregar_config
from voz import GPU_LOCK

TAXA = 16000
IDIOMAS_AMIGO = ("en", "ja", "th")

PROMPTS = {
    "pt": "Conversa informal em português do Brasil numa call de Discord, falando de jogos.",
    "en": "Casual English conversation on a Discord call about games.",
    "ja": "Discordの通話で、ゲームについての日常会話。",
    "th": "บทสนทนาสบาย ๆ ใน Discord เกี่ยวกับเกม",
}

# frases que o Whisper inventa em silêncio ou ruído (vêm de legendas de vídeo do treino)
_INVENTADAS = [
    "legendas pela comunidade amara", "obrigado por assistir", "obrigada por assistir", "inscreva-se no canal",
    "thanks for watching", "thank you for watching", "please subscribe", "subtitles by", "like and subscribe",
    "amara.org", "transcription by", "ご視聴ありがとうございました", "ご清聴ありがとうございました",
    "チャンネル登録", "最後までご視聴", "字幕", "ขอบคุณที่รับชม", "ซับไตเติ้ล", "กดติดตาม",
]
_SO_SIMBOLOS = re.compile(r"^[\W_♪♫]*$")

_modelo = None
_nome = ""
_carga = threading.Lock()
_passa_alta = None


def carregar(log: Callable[[str], None] = print):
    global _modelo, _nome
    cfg = carregar_config()
    nome = str(cfg.get("whisper_model") or "medium")
    with _carga:
        if _modelo is not None and _nome == nome:
            return _modelo
        import torch
        import whisper

        dispositivo = "cuda" if torch.cuda.is_available() and cfg.get("usar_cuda", True) else "cpu"
        log(f"Carregando o reconhecimento de voz (Whisper {nome})...")
        modelo = whisper.load_model(nome, device=dispositivo)
        log("Aquecendo o reconhecimento de voz...")
        with GPU_LOCK:
            # a primeira transcrição na GPU compila os kernels e leva ~30 s
            modelo.transcribe(np.zeros(TAXA, np.float32), language="pt", fp16=dispositivo == "cuda", verbose=None)
        _modelo, _nome = modelo, nome
        return modelo


def _preparar(audio: np.ndarray, perfil: str) -> np.ndarray:
    global _passa_alta
    a = np.asarray(audio, dtype=np.float32).copy()
    a -= float(a.mean()) if len(a) else 0.0
    if perfil == "mic":
        from scipy.signal import butter, sosfilt

        if _passa_alta is None:
            _passa_alta = butter(2, 80, "highpass", fs=TAXA, output="sos")
        a = sosfilt(_passa_alta, a).astype(np.float32)
    rms = float(np.sqrt(np.mean(a**2))) if len(a) else 0.0
    pico = float(np.max(np.abs(a))) if len(a) else 0.0
    if rms > 1e-5:
        a *= min(0.1 / rms, 0.95 / max(pico, 1e-6), 30.0)
    return a


def _normalizar(t: str) -> str:
    t = unicodedata.normalize("NFKC", t).lower()
    return re.sub(r"[\s.,!?！？。、…'\"]+", " ", t).strip()


def parece_inventado(texto: str) -> bool:
    t = _normalizar(texto)
    if not t or _SO_SIMBOLOS.match(t):
        return True
    if any(f in t for f in _INVENTADAS) and len(t) < 60:
        return True
    palavras = t.split()
    if len(palavras) >= 6 and len(set(palavras)) <= max(1, len(palavras) // 4):
        return True
    return False


def detectar_idioma(modelo, audio: np.ndarray, permitidos=IDIOMAS_AMIGO) -> tuple[str, float]:
    import whisper

    mel = whisper.log_mel_spectrogram(whisper.pad_or_trim(audio), modelo.dims.n_mels).to(modelo.device)
    _, probs = modelo.detect_language(mel)
    melhor = max(permitidos, key=lambda c: probs.get(c, 0.0))
    return melhor, float(probs.get(melhor, 0.0))


def transcrever(audio16k: np.ndarray, idioma: str, perfil: str = "discord") -> tuple[str, str]:
    """Devolve (texto, idioma). Com idioma "auto" o Whisper escolhe entre inglês, japonês e tailandês."""
    if len(audio16k) < TAXA * 0.3:
        return "", idioma
    modelo = carregar()
    a = _preparar(audio16k, perfil)
    with GPU_LOCK:
        if idioma == "auto":
            idioma, _ = detectar_idioma(modelo, a)
        res = modelo.transcribe(
            a,
            language=idioma,
            task="transcribe",
            temperature=(0.0, 0.2, 0.4, 0.6),
            condition_on_previous_text=False,
            no_speech_threshold=0.6,
            logprob_threshold=-1.0,
            compression_ratio_threshold=2.4,
            initial_prompt=PROMPTS.get(idioma),
            fp16=modelo.device.type == "cuda",
            verbose=None,
        )
    partes = []
    for s in res.get("segments") or []:
        t = (s.get("text") or "").strip()
        sem_fala = float(s.get("no_speech_prob", 0.0))
        confianca = float(s.get("avg_logprob", 0.0))
        if not t or (sem_fala > 0.6 and confianca < -0.8) or confianca < -1.5 or parece_inventado(t):
            continue
        partes.append(t)
    texto = ("" if idioma in ("ja", "zh") else " ").join(partes).strip()
    return ("" if parece_inventado(texto) else texto), idioma
