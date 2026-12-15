from __future__ import annotations

import json
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

import requests

from config import DATA_DIR, carregar_config

URL = "https://generativelanguage.googleapis.com/v1beta/models"
ARQUIVO_COTA = DATA_DIR / "gemini_cota.json"
RECUSAS = {"PROHIBITED_CONTENT", "SAFETY", "BLOCKLIST", "SPII", "IMAGE_SAFETY"}

_lock = threading.Lock()
_bloqueado: dict[str, float] = {}
_sem_thinking: set[str] = set()
_lido = False


class ErroGemini(RuntimeError):
    pass


class SemChave(ErroGemini):
    pass


class SemCota(ErroGemini):
    def __init__(self, volta_em: float):
        self.volta_em = volta_em
        super().__init__(f"A cota grátis acabou. Volta às {datetime.fromtimestamp(volta_em):%H:%M}.")


class Recusado(ErroGemini):
    """O filtro do Google recusou o conteúdo. Não há o que fazer além de pular."""


def chave(cfg: dict[str, Any] | None = None) -> str:
    cfg = cfg if cfg is not None else carregar_config()
    return (cfg.get("gemini_api_key") or os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()


def proximo_reset(agora: float | None = None) -> float:
    # a cota diária do plano grátis zera à meia-noite do horário do Pacífico
    try:
        from zoneinfo import ZoneInfo

        fuso = ZoneInfo("America/Los_Angeles")
    except Exception:
        fuso = timezone(timedelta(hours=-8))
    dt = datetime.fromtimestamp(agora or time.time(), fuso)
    return (dt + timedelta(days=1)).replace(hour=0, minute=0, second=30, microsecond=0).timestamp()


def _ler() -> None:
    global _lido
    if _lido:
        return
    _lido = True
    try:
        agora = time.time()
        dados = json.loads(ARQUIVO_COTA.read_text(encoding="utf-8"))
        _bloqueado.update({m: float(t) for m, t in dados.items() if float(t) > agora})
    except Exception:
        pass


def _gravar() -> None:
    agora = time.time()
    try:
        ARQUIVO_COTA.write_text(json.dumps({m: t for m, t in _bloqueado.items() if t > agora}), encoding="utf-8")
    except Exception:
        pass


def bloquear(modelo: str, ate: float) -> None:
    with _lock:
        _ler()
        _bloqueado[modelo] = max(_bloqueado.get(modelo, 0.0), ate)
        _gravar()


def livre(modelo: str) -> bool:
    with _lock:
        _ler()
        return _bloqueado.get(modelo, 0.0) <= time.time()


def bloqueado_ate(modelo: str) -> float:
    with _lock:
        _ler()
        t = _bloqueado.get(modelo, 0.0)
        return t if t > time.time() else 0.0


def _thinking(modelo: str) -> dict[str, Any] | None:
    if modelo in _sem_thinking or "pro" in modelo or "latest" in modelo:
        return None
    if modelo.startswith("gemini-2.5"):
        return {"thinkingBudget": 0}
    if modelo.startswith(("gemini-3", "gemini-4")):
        return {"thinkingLevel": "minimal"}
    return None


def _analisar_429(r: requests.Response) -> tuple[float, bool]:
    segundos, diaria = 60.0, False
    try:
        for d in r.json().get("error", {}).get("details", []) or []:
            tipo = d.get("@type", "")
            if tipo.endswith("RetryInfo"):
                segundos = float(str(d.get("retryDelay", "60s")).rstrip("s") or 60)
            elif tipo.endswith("QuotaFailure"):
                for v in d.get("violations", []) or []:
                    if "perday" in (v.get("quotaId", "") + v.get("quotaMetric", "")).lower().replace("_", ""):
                        diaria = True
    except Exception:
        pass
    return segundos, diaria


def gerar(
    conteudo: str | list[dict[str, Any]],
    modelos: list[str],
    *,
    schema: dict[str, Any] | None = None,
    temperatura: float = 0.3,
    timeout: float = 15.0,
    rapido: bool = True,
    esperar_minuto: bool = False,
    log: Callable[[str], None] | None = None,
    cfg: dict[str, Any] | None = None,
) -> tuple[str, str]:
    """Tenta os modelos na ordem e devolve (texto, modelo). Com schema o texto vem em JSON."""
    cfg = cfg if cfg is not None else carregar_config()
    k = chave(cfg)
    if not k:
        raise SemChave("Coloque a chave do Gemini em Configurações.")
    partes = [{"text": conteudo}] if isinstance(conteudo, str) else conteudo
    erros: list[str] = []
    for modelo in modelos:
        if not livre(modelo):
            continue
        for _ in range(4):
            gen: dict[str, Any] = {"temperature": temperatura}
            if schema:
                gen["responseMimeType"] = "application/json"
                gen["responseSchema"] = schema
            if rapido and _thinking(modelo):
                gen["thinkingConfig"] = _thinking(modelo)
            try:
                r = requests.post(
                    f"{URL}/{modelo}:generateContent",
                    headers={"x-goog-api-key": k},
                    json={"contents": [{"parts": partes}], "generationConfig": gen},
                    timeout=timeout,
                )
            except requests.Timeout:
                erros.append(f"{modelo}: demorou demais")
                break
            except requests.RequestException as erro:
                erros.append(f"{modelo}: {type(erro).__name__}")
                break
            if r.status_code == 429:
                segundos, diaria = _analisar_429(r)
                if esperar_minuto and not diaria and segundos <= 90:
                    if log:
                        log(f"Limite por minuto do {modelo}, esperando {segundos:.0f} s...")
                    time.sleep(segundos + 1)
                    continue
                bloquear(modelo, proximo_reset() if diaria or segundos > 3600 else time.time() + max(segundos, 30.0))
                if log and diaria:
                    log(f"Cota diária do {modelo} acabou.")
                erros.append(f"{modelo}: sem cota")
                break
            if r.status_code == 400 and "thinking" in r.text.lower() and modelo not in _sem_thinking:
                _sem_thinking.add(modelo)
                continue
            if r.status_code in (400, 401, 403) and "api key" in r.text.lower():
                raise SemChave("A chave do Gemini é inválida.")
            if r.status_code >= 400:
                erros.append(f"{modelo}: HTTP {r.status_code}")
                break
            dados = r.json()
            candidato = (dados.get("candidates") or [{}])[0]
            texto = "".join(p.get("text", "") for p in candidato.get("content", {}).get("parts", []) if not p.get("thought"))
            if texto.strip():
                return texto, modelo
            motivo = candidato.get("finishReason") or (dados.get("promptFeedback") or {}).get("blockReason") or "vazio"
            if motivo in RECUSAS:
                raise Recusado(motivo)
            erros.append(f"{modelo}: resposta vazia ({motivo})")
            break
    pendentes = [bloqueado_ate(m) for m in modelos]
    if modelos and all(pendentes):
        raise SemCota(min(pendentes))
    raise ErroGemini("; ".join(erros) or "nenhum modelo disponível")


def gerar_json(conteudo, modelos, schema, **kw) -> tuple[Any, str]:
    texto, modelo = gerar(conteudo, modelos, schema=schema, **kw)
    return json.loads(texto), modelo


def testar_chave(k: str) -> tuple[bool, str]:
    try:
        r = requests.get(f"{URL}?pageSize=200", headers={"x-goog-api-key": k.strip()}, timeout=15)
    except requests.RequestException as erro:
        return False, f"Sem conexão: {type(erro).__name__}"
    if r.status_code != 200:
        return False, "Chave inválida ou sem permissão." if r.status_code in (400, 401, 403) else f"HTTP {r.status_code}"
    nomes = [m["name"].split("/")[-1] for m in r.json().get("models", [])]
    return True, f"Chave funcionando ({sum('gemini' in n for n in nomes)} modelos liberados)."
