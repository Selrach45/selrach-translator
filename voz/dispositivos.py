# os índices mudam quando um fone ou Bluetooth conecta, então os dispositivos são guardados pelo nome
from __future__ import annotations

import sounddevice as sd

from voz import wasapi


def _wasapi_hostapi() -> int | None:
    for i, h in enumerate(sd.query_hostapis()):
        if "WASAPI" in h["name"]:
            return i
    return None


def nomes_entradas() -> list[str]:
    return [d.nome for d in wasapi.listar_entradas()]


def nomes_saidas() -> list[str]:
    return [d.nome for d in wasapi.listar_saidas()]


def padrao_saida() -> str:
    for d in wasapi.listar_saidas():
        if d.padrao:
            return d.nome
    return ""


def indice_sd(nome: str | None, entrada: bool) -> int | None:
    if not nome:
        return None
    api = _wasapi_hostapi()
    chave = "max_input_channels" if entrada else "max_output_channels"
    alvo = nome.lower()
    candidatos = []
    for i, d in enumerate(sd.query_devices()):
        if d[chave] <= 0:
            continue
        nm = d["name"].lower()
        if nm == alvo or alvo in nm or nm in alvo:
            candidatos.append((d["hostapi"] != api, len(nm), i))
    return sorted(candidatos)[0][2] if candidatos else None


def configuracao_wasapi():
    try:
        # deixa o Windows converter a taxa de amostragem (16 kHz, 24 kHz)
        return sd.WasapiSettings(auto_convert=True)
    except Exception:
        return None
