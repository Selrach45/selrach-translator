from __future__ import annotations

import threading
import time
from collections import deque

import numpy as np
import sounddevice as sd

from voz import dispositivos

TAXA = 24000


class _Buffer:
    def __init__(self):
        self._partes: deque[np.ndarray] = deque()
        self._pos = 0
        self._lock = threading.Lock()

    def adicionar(self, audio: np.ndarray) -> None:
        with self._lock:
            self._partes.append(audio)

    def limpar(self) -> None:
        with self._lock:
            self._partes.clear()
            self._pos = 0

    @property
    def vazio(self) -> bool:
        return not self._partes

    def callback(self, outdata, frames, _tempo, _status) -> None:
        saida = outdata[:, 0]
        feito = 0
        with self._lock:
            while feito < frames and self._partes:
                atual = self._partes[0]
                n = min(frames - feito, len(atual) - self._pos)
                saida[feito:feito + n] = atual[self._pos:self._pos + n]
                feito += n
                self._pos += n
                if self._pos >= len(atual):
                    self._partes.popleft()
                    self._pos = 0
        saida[feito:] = 0


class Saida:
    """Mantém os dispositivos abertos e toca o mesmo áudio em todos (cabo virtual + fone)."""

    def __init__(self, nomes: list[str | None]):
        self._streams: list[sd.OutputStream] = []
        self._buffers: list[_Buffer] = []
        self.erros: list[str] = []
        for nome in dict.fromkeys(nomes):
            idx = dispositivos.indice_sd(nome, entrada=False) if nome else None
            if nome and idx is None:
                self.erros.append(f"saída não encontrada: {nome}")
                continue
            buf = _Buffer()
            try:
                s = sd.OutputStream(
                    device=idx, samplerate=TAXA, channels=1, dtype="float32", callback=buf.callback,
                    extra_settings=dispositivos.configuracao_wasapi() if idx is not None else None,
                )
                s.start()
            except Exception as erro:
                self.erros.append(f"{nome or 'saída padrão'}: {erro}")
                continue
            self._streams.append(s)
            self._buffers.append(buf)

    def tocar(self, audio: np.ndarray, taxa: int = TAXA) -> None:
        audio = np.asarray(audio, dtype=np.float32).reshape(-1)
        if taxa != TAXA:
            from voz.motor import reamostrar

            audio = reamostrar(audio, taxa, TAXA)
        for b in self._buffers:
            b.adicionar(audio)

    @property
    def tocando(self) -> bool:
        return any(not b.vazio for b in self._buffers)

    def esperar(self, limite: float = 60.0) -> None:
        fim = time.time() + limite
        while self.tocando and time.time() < fim:
            time.sleep(0.02)

    def interromper(self) -> None:
        for b in self._buffers:
            b.limpar()

    def fechar(self) -> None:
        for s in self._streams:
            try:
                s.stop()
                s.close()
            except Exception:
                pass
        self._streams.clear()
        self._buffers.clear()
