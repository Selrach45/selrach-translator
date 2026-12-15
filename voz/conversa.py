from __future__ import annotations

import queue
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Callable

import numpy as np

from config import carregar_config
from voz import dispositivos, motor, reconhecimento, wasapi
from voz.saida import Saida

NOMES = {"en": "EN", "ja": "JA", "th": "TH", "pt": "PT"}


@dataclass
class Evento:
    tipo: str  # status | amigo | eu | erro
    texto: str = ""
    original: str = ""
    extra: dict | None = None


class ModoConversa:
    """O amigo é ouvido pelo áudio do Discord; você fala segurando a tecla e sai na sua voz clonada."""

    def __init__(self, on_evento: Callable[[Evento], None]):
        self.on_evento = on_evento
        self.cfg = carregar_config()
        self._ativo = threading.Event()
        self._fila_amigo: queue.Queue = queue.Queue(maxsize=6)
        self._fila_eu: queue.Queue = queue.Queue(maxsize=3)
        self.tradutor = motor.TradutorConversa()
        self.voz = motor.Voz()
        self.saida: Saida | None = None
        self.pronto = threading.Event()
        self.nivel_amigo = 0.0
        self.nivel_mic = 0.0
        self.falando = False
        escolhido = self.cfg.get("voz_idioma_amigo") or "en"
        self.auto = escolhido == "auto"
        self.idioma_amigo = "en" if self.auto else escolhido

    def _emitir(self, tipo: str, texto: str = "", original: str = "", **extra) -> None:
        try:
            self.on_evento(Evento(tipo, texto, original, extra or None))
        except Exception:
            pass

    def iniciar(self) -> None:
        self._ativo.set()
        for alvo in (self._carregar, self._loop_amigo, self._worker_amigo, self._loop_microfone, self._worker_eu):
            threading.Thread(target=self._protegido, args=(alvo,), daemon=True).start()

    def parar(self) -> None:
        self._ativo.clear()
        if self.saida is not None:
            self.saida.interromper()

    @property
    def ativo(self) -> bool:
        return self._ativo.is_set()

    def _protegido(self, fn) -> None:
        try:
            fn()
        except Exception as erro:
            self._emitir("erro", f"{fn.__name__.strip('_')}: {erro}")

    def _carregar(self) -> None:
        reconhecimento.carregar(log=lambda m: self._emitir("status", m))
        try:
            self.voz.carregar(log=lambda m: self._emitir("status", m))
        except Exception as erro:
            self._emitir("erro", f"Voz clonada indisponível ({erro}). Usando a voz do Google.")
        self.saida = Saida(self._saidas())
        for e in self.saida.erros:
            self._emitir("erro", e)
        if not self._ativo.is_set():
            self.saida.fechar()
            return
        self.pronto.set()
        tecla = self.cfg.get("tecla_falar", "alt").upper()
        self._emitir("status", f"Pronto. Segure {tecla} para falar; o amigo é traduzido sozinho.")

    def _saidas(self) -> list[str | None]:
        cabo = self.cfg.get("voz_saida_cabo") or ""
        saidas: list[str | None] = [cabo] if cabo else []
        if self.cfg.get("voz_monitorar", True) or not cabo:
            monitor = self.cfg.get("voz_saida_monitor") or dispositivos.padrao_saida() or None
            if monitor != cabo:
                saidas.append(monitor)
        if not cabo:
            self._emitir("erro", "Nenhum cabo virtual escolhido: sua voz traduzida só toca no seu fone.")
        return saidas

    def _abrir_captura_amigo(self):
        fonte = (self.cfg.get("voz_fonte_amigo") or "processo:Discord.exe").strip()
        if fonte.startswith("pid:"):
            return wasapi.CapturaProcesso(int(fonte[4:]))
        if fonte.startswith("processo:"):
            exe = fonte.split(":", 1)[1] or "Discord.exe"
            pid = wasapi.pid_raiz(exe)
            if pid:
                self._emitir("status", f"Ouvindo só o {exe}.")
                return wasapi.CapturaProcesso(pid)
            self._emitir("erro", f"{exe} não está aberto; ouvindo tudo que toca no PC.")
            return wasapi.CapturaLoopback(None)
        return wasapi.CapturaLoopback(fonte or None)

    def _loop_amigo(self) -> None:
        cap = self._abrir_captura_amigo()
        cap.abrir()
        try:
            taxa = cap.taxa
            pre = deque(maxlen=max(1, int(0.4 / (cap.bloco_ms / 1000))))
            piso = 1e-4
            seg: list[np.ndarray] = []
            falando = False
            silencio = 0.0
            fala_seguida = 0
            limiar_min = float(self.cfg.get("voz_vad_min", 0.006))
            fim_silencio = float(self.cfg.get("voz_vad_silencio", 0.7))
            max_seg = float(self.cfg.get("voz_vad_max", 15.0))
            while self._ativo.is_set():
                bloco = cap.ler()
                if not len(bloco):
                    continue
                rms = float(np.sqrt(np.mean(bloco**2)))
                self.nivel_amigo = rms
                limiar = max(limiar_min, piso * 4)
                if not falando:
                    if rms < limiar:
                        piso = 0.97 * piso + 0.03 * min(rms, 0.05)
                    pre.append(bloco)
                    fala_seguida = fala_seguida + 1 if rms > limiar else 0
                    if fala_seguida >= 3:
                        falando = True
                        seg = list(pre)
                        silencio = 0.0
                    continue
                seg.append(bloco)
                silencio = silencio + len(bloco) / taxa if rms < limiar * 0.7 else 0.0
                total = sum(len(s) for s in seg) / taxa
                if silencio < fim_silencio and total < max_seg:
                    continue
                audio = np.concatenate(seg)
                resto = np.zeros(0, np.float32)
                if silencio < fim_silencio:
                    # fala longa sem pausa: corta no ponto mais baixo dos últimos 3 s
                    audio, resto = _cortar_na_pausa(audio, taxa)
                falando = silencio < fim_silencio
                seg = [resto] if falando else []
                fala_seguida = 0
                pre.clear()
                if total - silencio >= 0.45 and self.pronto.is_set():
                    try:
                        self._fila_amigo.put_nowait(motor.reamostrar(audio, taxa))
                    except queue.Full:
                        self._emitir("erro", "Muita fala acumulada; pulei um trecho do amigo.")
        finally:
            cap.fechar()

    def _worker_amigo(self) -> None:
        while self._ativo.is_set():
            try:
                audio = self._fila_amigo.get(timeout=0.5)
            except queue.Empty:
                continue
            t0 = time.time()
            texto, idioma = reconhecimento.transcrever(audio, "auto" if self.auto else self.idioma_amigo, "discord")
            if not texto:
                continue
            if self.auto:
                self.idioma_amigo = idioma
            trad = self.tradutor.traduzir(texto, idioma, "pt", "o amigo")
            self._emitir("amigo", trad or "(sem tradução)", texto, segundos=round(time.time() - t0, 1), idioma=NOMES.get(idioma, idioma))

    def _loop_microfone(self) -> None:
        import keyboard
        import sounddevice as sd

        nome = self.cfg.get("voz_microfone") or ""
        idx = dispositivos.indice_sd(nome, entrada=True) if nome else None
        if nome and idx is None:
            self._emitir("erro", f"Microfone não encontrado: {nome}. Usando o padrão do Windows.")
        taxa = reconhecimento.TAXA
        pre: deque = deque(maxlen=int(0.4 * taxa / 320))
        gravando: list[np.ndarray] = []
        estado = {"gravando": False}

        def cb(indata, _frames, _t, _status):
            bloco = indata[:, 0].copy()
            self.nivel_mic = float(np.sqrt(np.mean(bloco**2)))
            (gravando if estado["gravando"] else pre).append(bloco)

        tecla = self.cfg.get("tecla_falar", "alt")
        pos_roll = float(self.cfg.get("audio_post_roll_ms", 250)) / 1000.0
        with sd.InputStream(device=idx, samplerate=taxa, channels=1, dtype="float32", blocksize=320, callback=cb,
                            extra_settings=dispositivos.configuracao_wasapi() if idx is not None else None):
            while self._ativo.is_set():
                time.sleep(0.02)
                if not self.pronto.is_set():
                    continue
                apertada = keyboard.is_pressed(tecla)
                if apertada and not estado["gravando"]:
                    gravando.clear()
                    gravando.extend(pre)
                    estado["gravando"] = True
                    self.falando = True
                    self._emitir("status", "Gravando... solte a tecla quando terminar.")
                elif estado["gravando"] and not apertada:
                    time.sleep(pos_roll)
                    estado["gravando"] = False
                    self.falando = False
                    audio = np.concatenate(gravando) if gravando else np.zeros(0, np.float32)
                    if len(audio) / taxa < 0.4:
                        self._emitir("status", "Fala curta demais, ignorei.")
                        continue
                    try:
                        self._fila_eu.put_nowait(audio)
                    except queue.Full:
                        self._emitir("erro", "Ainda estou falando a frase anterior; espere um pouco.")

    def _worker_eu(self) -> None:
        while self._ativo.is_set():
            try:
                audio = self._fila_eu.get(timeout=0.5)
            except queue.Empty:
                continue
            destino = self.idioma_amigo
            t0 = time.time()
            self._emitir("status", "Transcrevendo...")
            texto, _ = reconhecimento.transcrever(audio, "pt", "mic")
            if not texto:
                self._emitir("status", "Não entendi. Tente de novo mais perto do microfone.")
                continue
            trad = self.tradutor.traduzir(texto, "pt", destino, "você")
            if not trad:
                self._emitir("erro", "A tradução falhou.")
                continue
            self._emitir("eu", trad, texto, segundos=round(time.time() - t0, 1), idioma=NOMES.get(destino, destino))
            primeiro = True
            for frase in motor.dividir_frases(trad):
                try:
                    for pedaco in self.voz.falar(frase, destino):
                        if not self._ativo.is_set() or self.saida is None:
                            break
                        self.saida.tocar(pedaco, motor.TAXA_VOZ)
                        if primeiro:
                            primeiro = False
                            self._emitir("status", f"Falando ({time.time() - t0:.1f} s até começar).")
                except Exception as erro:
                    self._emitir("erro", f"A voz falhou: {erro}")
                    break
        if self.saida is not None:
            self.saida.fechar()


def _cortar_na_pausa(audio: np.ndarray, taxa: int) -> tuple[np.ndarray, np.ndarray]:
    janela = int(taxa * 0.1)
    inicio = max(janela, len(audio) - 3 * taxa)
    melhor, menor = len(audio), float("inf")
    for p in range(inicio, len(audio) - janela, janela // 2):
        e = float(np.mean(audio[p:p + janela] ** 2))
        if e < menor:
            melhor, menor = p + janela // 2, e
    return audio[:melhor], audio[melhor:]
