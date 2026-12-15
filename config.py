from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

APP_DIR = Path(__file__).resolve().parent
DATA_DIR = APP_DIR / "data"
TEMP_DIR = DATA_DIR / "temp"
CONFIG_FILE = DATA_DIR / "config.json"
VOICE_SAMPLE_FILE = DATA_DIR / "minha_voz.wav"

MODELOS_RAPIDOS = ["gemini-3.5-flash-lite", "gemini-flash-lite-latest", "gemini-3.1-flash-lite", "gemini-2.5-flash-lite", "gemini-2.5-flash"]
MODELOS_VISAO = ["gemini-3.6-flash", "gemini-2.5-flash", "gemini-3.5-flash", "gemini-3.5-flash-lite"]
MODELOS_ROTEIRO = ["gemini-3.6-flash", "gemini-3.7-flash", "gemini-3.8-flash", "gemini-2.5-flash", "gemini-3.5-flash"]
MODELOS_HOOK = ["gemini-2.5-flash", "gemini-3.5-flash-lite", "gemini-flash-lite-latest", "gemini-3.1-flash-lite"]

DEFAULT_CONFIG: dict[str, Any] = {
    "config_schema_version": 5,
    "gemini_api_key": "",
    "usar_cuda": True,
    "overlay_alpha": 0.88,
    "texto_destino_padrao": "en",
    "texto_models": MODELOS_RAPIDOS,

    "tela_jogo": "Azur Promilia",
    "tela_auto": False,
    "tela_tecla": "f9",
    "tela_tecla_ia": "f10",
    "tela_models": MODELOS_VISAO,
    "tela_menus_models": MODELOS_RAPIDOS,
    "tela_menus_motor": "gemini",

    "vn_patch_pasta": "",
    "vn_patch_largura": 50,
    "vn_patch_continuar": True,
    "vn_lote_models": MODELOS_ROTEIRO,
    "vn_hook_models": MODELOS_HOOK,
    "vn_hook_flush_ms": 400,
    "vn_hook_codepage": 932,
    "vn_hook_overlay": True,
    "vn_hook_overlay_area": None,
    "vn_hook_embed_wait_ms": 12000,
    "vn_hook_embed_display": 0,
    "vn_hook_embed_font": "",
    "vn_hook_embed_sem_acentos": False,
    "vn_hook_embed_max_chars": 0,
    "vn_translation_context_lines": 4,
    "vn_name_glossary": {},

    "whisper_model": "medium",
    "tecla_falar": "alt",
    "voz_idioma_amigo": "en",
    "voz_microfone": "",
    "voz_fonte_amigo": "processo:Discord.exe",
    "voz_saida_cabo": "",
    "voz_saida_monitor": "",
    "voz_monitorar": True,
    "voz_legenda": True,
    "voz_tts_motor": "xtts",
    "voz_models": MODELOS_RAPIDOS,
    "voz_timeout_traducao": 5.0,
    "voice_sample": "",
}

_OBSOLETAS = {
    "screen_area", "ocr_interval_ms", "ocr_gpu", "captura_atraso_ms", "debug_ocr", "vn_search_bottom_ratio",
    "vn_stable_captures", "vn_api_settle_seconds", "vn_api_min_interval_sec", "vn_api_retry_cooldown_sec",
    "vn_api_use_textbox_crop", "vn_api_send_full_and_crop", "discord_chat_interval_ms", "discord_chat_settle_seconds",
    "discord_chat_min_interval_sec", "discord_chat_retry_cooldown_sec", "discord_chat_provider", "discord_chat_target_lang",
    "discord_chat_area", "vn_change_threshold", "vn_show_status_messages", "vn_text_similarity_threshold",
    "vn_ocr_use_auto_textbox_crop", "vn_japanese_line_ocr", "vn_japanese_max_lines", "vn_japanese_text_top_crop",
    "vn_japanese_text_bottom_crop", "vn_japanese_text_left_crop", "vn_japanese_text_right_crop", "vn_engine", "vn_ui_mode",
    "vn_translation_refine", "gemini_translation_model", "openai_translation_model", "vn_api_provider", "gemini_model",
    "openai_model", "openai_api_key", "vn_api_max_image_width", "vn_hook_model", "tentar_xtts_tailandes", "microfone_index",
    "discord_audio_index", "saida_audio_nome", "escutar_discord_automatico", "tecla_escutar_discord", "listen_timeout_mic",
    "listen_limit_mic", "listen_timeout_discord", "listen_timeout_discord_auto", "listen_limit_discord", "max_gravacao_fala",
    "max_gravacao_discord", "audio_min_rms", "audio_min_rms_mic", "audio_min_rms_discord", "audio_min_duration",
    "voice_preprocess_audio", "voice_translation_provider", "discord_energy_threshold", "whisper_beam_size",
    "whisper_no_speech_threshold",
}


def registrar_erro(tipo, valor, tb) -> None:
    import traceback
    from datetime import datetime

    try:
        DATA_DIR.mkdir(exist_ok=True)
        with open(DATA_DIR / "erros.log", "a", encoding="utf-8") as f:
            f.write(f"\n[{datetime.now():%Y-%m-%d %H:%M:%S}]\n" + "".join(traceback.format_exception(tipo, valor, tb)))
    except OSError:
        pass


def ativar_dpi_awareness() -> None:
    try:
        import ctypes

        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def amostra_de_voz(cfg: dict[str, Any] | None = None) -> Path:
    escolhida = Path((cfg or {}).get("voice_sample") or "")
    for p in (escolhida, VOICE_SAMPLE_FILE, APP_DIR / "minha_voz.wav"):
        if str(p) not in ("", ".") and p.is_file():
            return p
    return VOICE_SAMPLE_FILE


def _migrar(dados: dict[str, Any]) -> dict[str, Any]:
    for k in _OBSOLETAS:
        dados.pop(k, None)
    if dados.get("tela_jogo", "").startswith("_teste"):
        dados["tela_jogo"] = DEFAULT_CONFIG["tela_jogo"]
    if dados.get("voice_sample") and not Path(dados["voice_sample"]).is_file():
        dados["voice_sample"] = ""
    dados["config_schema_version"] = DEFAULT_CONFIG["config_schema_version"]
    return dados


def carregar_config() -> dict[str, Any]:
    DATA_DIR.mkdir(exist_ok=True)
    TEMP_DIR.mkdir(exist_ok=True)
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    try:
        dados = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        salvar_config(cfg)
        return cfg
    except Exception:
        return cfg
    if int(dados.get("config_schema_version", 0) or 0) < DEFAULT_CONFIG["config_schema_version"]:
        dados = _migrar(dados)
        cfg.update(dados)
        salvar_config(cfg)
        return cfg
    cfg.update(dados)
    return cfg


def salvar_config(config: dict[str, Any]) -> None:
    DATA_DIR.mkdir(exist_ok=True)
    tmp = CONFIG_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, CONFIG_FILE)
