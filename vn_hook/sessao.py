from __future__ import annotations

import ctypes
import json
import os
import threading
import time
from collections import deque
from ctypes import wintypes
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from config import DATA_DIR, carregar_config
from vn_hook.lunahook import HOSTINFO, DisplayMode, HookThread, LunaHost, LunaHookError
from vn_hook.traducao import TradutorVN, limpar_texto_hook, quebrar_linhas, remover_acentos, tags_preservadas, texto_parece_dialogo

PERFIS_FILE = DATA_DIR / "vn_hook_jogos.json"
LOG_FILE = DATA_DIR / "temp" / "vn_hook_log.txt"
# apps de chat e da Microsoft Store ficam nessas pastas; jogos quase nunca
_PASTAS_IGNORADAS = tuple(p.lower() for p in (
    os.environ.get("LOCALAPPDATA", ""),
    os.environ.get("WINDIR", "C:\\Windows"),
    os.path.join(os.environ.get("ProgramFiles", "C:\\Program Files"), "WindowsApps"),
) if p)

_IGNORAR_EXES = {
    "explorer.exe", "discord.exe", "chrome.exe", "msedge.exe", "firefox.exe", "steam.exe", "steamwebhelper.exe",
    "python.exe", "pythonw.exe", "code.exe", "textinputhost.exe", "applicationframehost.exe", "msedgewebview2.exe",
    "systemsettings.exe", "windowsterminal.exe", "powershell.exe", "cmd.exe", "nvidia app.exe", "obs64.exe",
    "nvidia overlay.exe", "lghub.exe", "armourycrate.exe", "msiafterburner.exe", "rtss.exe", "wallpaper64.exe",
}


def _log(msg: str) -> None:
    try:
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%H:%M:%S')}] {msg}\n")
    except Exception:
        pass


@dataclass
class JanelaJogo:
    hwnd: int
    pid: int
    titulo: str
    exe: str

    @property
    def exe_nome(self) -> str:
        return Path(self.exe).name if self.exe else f"pid{self.pid}"

    def rotulo(self) -> str:
        return f"{self.titulo[:60]}  —  {self.exe_nome} (pid {self.pid})"


def _exe_do_pid(pid: int) -> str:
    k32 = ctypes.windll.kernel32
    h = k32.OpenProcess(0x1000, False, pid)
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(1024)
        if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return buf.value
        return ""
    finally:
        k32.CloseHandle(h)


def listar_janelas() -> list[JanelaJogo]:
    user32 = ctypes.windll.user32
    meu_pid = ctypes.windll.kernel32.GetCurrentProcessId()
    janelas: list[JanelaJogo] = []
    vistos: set[int] = set()

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def enum(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd) or user32.GetWindow(hwnd, 4):  # GW_OWNER
            return True
        n = user32.GetWindowTextLengthW(hwnd)
        if n <= 0:
            return True
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in vistos or pid.value == meu_pid:
            return True
        exe = _exe_do_pid(pid.value)
        nome = Path(exe).name.lower() if exe else ""
        if nome in _IGNORAR_EXES or (exe and exe.lower().startswith(_PASTAS_IGNORADAS)):
            return True
        vistos.add(pid.value)
        janelas.append(JanelaJogo(int(hwnd), int(pid.value), buf.value, exe))
        return True

    user32.EnumWindows(enum, 0)
    return janelas


def retangulo_janela(hwnd: int) -> tuple[int, int, int, int] | None:
    r = wintypes.RECT()
    if ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(r)):
        return (r.left, r.top, r.right, r.bottom)
    return None


def _carregar_perfis() -> dict:
    try:
        return json.loads(PERFIS_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _salvar_perfis(perfis: dict) -> None:
    PERFIS_FILE.parent.mkdir(parents=True, exist_ok=True)
    PERFIS_FILE.write_text(json.dumps(perfis, ensure_ascii=False, indent=2), encoding="utf-8")


def _assinatura(th: HookThread) -> tuple[str, int, int]:
    # Igual ao LunaTranslator: endereços mudam entre execuções, mas o hookcode e os
    # 16 bits baixos de ctx/ctx2 são estáveis.
    return (th.hookcode, th.key[2] & 0xFFFF, th.key[3] & 0xFFFF)


@dataclass
class LinhaTexto:
    thread: HookThread
    textos: deque = field(default_factory=lambda: deque(maxlen=5))
    contagem: int = 0


_HOST: LunaHost | None = None
_HOST_LOCK = threading.Lock()


class SessaoHook:
    """Uma sessão por jogo conectado. Os callbacks chegam de threads do LunaHost."""

    def __init__(
        self,
        on_linhas: Callable[[], None] | None = None,
        on_traducao: Callable[[str, str], None] | None = None,
        on_status: Callable[[str], None] | None = None,
    ):
        self.on_linhas = on_linhas
        self.on_traducao = on_traducao
        self.on_status = on_status
        self.janela: JanelaJogo | None = None
        self.engine = ""
        self.linhas: dict[tuple, LinhaTexto] = {}
        self.selecionada: tuple | None = None
        self._selecionada_aplicada: tuple | None = None
        self.embed_ativo = False
        self.tradutor: TradutorVN | None = None
        self._lock = threading.Lock()
        self._fila_overlay: deque[str] = deque(maxlen=1)
        self._evento_fila = threading.Event()
        self._ativo = False
        self._inicio_conexao = 0.0

    @staticmethod
    def _host() -> LunaHost:
        global _HOST
        with _HOST_LOCK:
            if _HOST is None:
                cfg = carregar_config()
                _HOST = LunaHost(
                    flush_delay_ms=int(cfg.get("vn_hook_flush_ms", 400)),
                    codepage=int(cfg.get("vn_hook_codepage", 932)),
                )
            return _HOST

    def _status(self, msg: str) -> None:
        _log(msg)
        if self.on_status:
            try:
                self.on_status(msg)
            except Exception:
                pass

    @property
    def perfil(self) -> dict:
        if not self.janela:
            return {}
        return _carregar_perfis().get(self.janela.exe_nome, {})

    def _salvar_perfil(self, **campos) -> None:
        if not self.janela:
            return
        perfis = _carregar_perfis()
        p = perfis.setdefault(self.janela.exe_nome, {})
        p.update(campos)
        p["titulo"] = self.janela.titulo
        _salvar_perfis(perfis)

    def conectar(self, janela: JanelaJogo) -> None:
        host = self._host()
        host.on_connect = self._cb_connect
        host.on_disconnect = self._cb_disconnect
        host.on_thread_new = self._cb_thread_new
        host.on_thread_removed = self._cb_thread_removed
        host.on_output = self._cb_output
        host.on_info = self._cb_info
        host.on_embed_request = self._cb_embed
        self.janela = janela
        self.tradutor = TradutorVN(janela.exe_nome)
        self.embed_ativo = bool(self.perfil.get("embed", False))
        self._ativo = True
        self._inicio_conexao = time.time()
        threading.Thread(target=self._worker_overlay, daemon=True).start()
        self._status(f"Injetando hook em {janela.exe_nome}...")
        try:
            host.attach(janela.pid)
        except LunaHookError:
            self._ativo = False
            raise
        # Linhas que já existiam (reconexão com o mesmo processo).
        for th in host.threads():
            if th.pid == janela.pid:
                self._cb_thread_new(th)
        self._status("Hook conectado. Avance uma fala no jogo para as linhas de texto aparecerem.")

    def desconectar(self) -> None:
        self._ativo = False
        self._evento_fila.set()
        if self.janela and _HOST is not None:
            try:
                if self.selecionada:
                    _HOST.use_embed(self.selecionada, False)
                _HOST.detach(self.janela.pid)
            except Exception as erro:
                _log(f"detach falhou: {erro}")
        if self.tradutor:
            try:
                self.tradutor.salvar()
            except Exception:
                pass
        self.linhas.clear()
        self.selecionada = None

    def selecionar(self, key: tuple | None) -> None:
        host = self._host()
        anterior = self._selecionada_aplicada
        self._selecionada_aplicada = key
        if anterior and anterior != key:
            host.sync_thread(anterior, False)
            host.use_embed(anterior, False)
        self.selecionada = key
        if key is None:
            return
        host.sync_thread(key, True)
        linha = self.linhas.get(key)
        if linha:
            sig = _assinatura(linha.thread)
            self._salvar_perfil(hookcode=sig[0], ctx=sig[1], ctx2=sig[2], hookname=linha.thread.name)
            self._status(f"Linha escolhida: {linha.thread.name}")
        self._aplicar_embed()

    def definir_embed(self, ativo: bool) -> None:
        self.embed_ativo = bool(ativo)
        self._salvar_perfil(embed=self.embed_ativo)
        self._aplicar_embed()

    def _aplicar_embed(self) -> None:
        if not self.selecionada or not self.janela:
            return
        host = self._host()
        linha = self.linhas.get(self.selecionada)
        pode = bool(linha and linha.thread.embedable)
        usar = self.embed_ativo and pode
        cfg = carregar_config()
        if usar:
            host.embed_settings(
                self.janela.pid,
                wait_ms=int(cfg.get("vn_hook_embed_wait_ms", 12000)),
                display_mode=int(cfg.get("vn_hook_embed_display", DisplayMode.TRANS)),
                font_family=str(cfg.get("vn_hook_embed_font", "") or ""),
            )
        host.use_embed(self.selecionada, usar)
        if self.embed_ativo and not pode:
            self._status("Esta linha não aceita tradução dentro do jogo; usando legenda (overlay).")
        elif usar:
            self._status("Tradução dentro do jogo ativada para esta linha.")

    def linha_embedavel(self) -> bool:
        linha = self.linhas.get(self.selecionada) if self.selecionada else None
        return bool(linha and linha.thread.embedable)

    def adicionar_glossario(self, original: str, traducao: str) -> None:
        if self.tradutor and original.strip() and traducao.strip():
            self.tradutor.glossario[original.strip()] = traducao.strip()
            self.tradutor.salvar()

    def _e_meu(self, pid: int) -> bool:
        return bool(self._ativo and self.janela and pid == self.janela.pid)

    def _cb_connect(self, pid: int) -> None:
        if not self._e_meu(pid):
            return
        self._status("Jogo conectado ao hook.")
        hc = self.perfil.get("hookcode", "")
        # Códigos manuais (H...) precisam ser reinseridos a cada execução.
        if hc and hc.startswith(("H", "E")) and not hc.startswith("HB"):
            try:
                self._host().insert_hook_code(pid, hc)
            except Exception as erro:
                _log(f"insert_hook_code falhou: {erro}")

    def _cb_disconnect(self, pid: int) -> None:
        if not self._e_meu(pid):
            return
        if time.time() - self._inicio_conexao < 20:
            # Hook antigo ainda dentro do jogo (tradutor fechado à força): não reconecta.
            self._status("O jogo ainda tem um hook antigo de uma sessão anterior. Feche e abra o jogo de novo, depois clique em Conectar.")
        else:
            self._status("O jogo fechou ou desconectou do hook.")
        self.linhas.clear()
        self.selecionada = None
        if self.on_linhas:
            self.on_linhas()

    def _cb_info(self, kind: int, texto: str) -> None:
        if kind == HOSTINFO.EngineType:
            self.engine = texto
            self._status(f"Engine detectada: {texto}")
        elif kind in (HOSTINFO.Warning, HOSTINFO.EmuWarning):
            self._status(f"Aviso do hook: {texto}")
        else:
            _log(f"console: {texto}")

    def _cb_thread_new(self, th: HookThread) -> None:
        if not self._e_meu(th.pid):
            return
        with self._lock:
            if th.key not in self.linhas:
                self.linhas[th.key] = LinhaTexto(th)
            else:
                self.linhas[th.key].thread = th
        p = self.perfil
        if self.selecionada is None and p.get("hookcode") and _assinatura(th) == (p["hookcode"], p.get("ctx", 0), p.get("ctx2", 0)):
            self._status(f"Linha salva reconhecida automaticamente: {th.name}")
            self.selecionada = th.key  # marca já para não disparar duas vezes
            # Fora da thread nativa: chamar a DLL de dentro do callback pode travar.
            threading.Thread(target=self.selecionar, args=(th.key,), daemon=True).start()
        if self.on_linhas:
            self.on_linhas()

    def _cb_thread_removed(self, th: HookThread) -> None:
        with self._lock:
            self.linhas.pop(th.key, None)
        if self.selecionada == th.key:
            self.selecionada = None
        if self.on_linhas:
            self.on_linhas()

    def _cb_output(self, th: HookThread, texto: str) -> None:
        if not self._e_meu(th.pid):
            return
        texto = limpar_texto_hook(texto)
        if not texto:
            return
        with self._lock:
            linha = self.linhas.get(th.key)
            if linha is None:
                linha = self.linhas[th.key] = LinhaTexto(th)
            linha.textos.append(texto)
            linha.contagem += 1
        if th.key == self.selecionada:
            _log(f"TEXTO: {texto!r}")
            # Com embed ligado o jogo pede a tradução sozinho (_responder_embed), e o
            # texto da saída vem com o nome do falante grudado: traduzir aqui gastaria
            # uma segunda requisição por fala.
            if not (self.embed_ativo and th.embedable):
                self._fila_overlay.append(texto)
                self._evento_fila.set()
        if self.on_linhas:
            self.on_linhas()

    def _cb_embed(self, texto: str, key: tuple) -> None:
        # Responde em outra thread: o callback nativo não pode ficar bloqueado.
        threading.Thread(target=self._responder_embed, args=(texto, key), daemon=True).start()

    def _responder_embed(self, texto: str, key: tuple) -> None:
        host = self._host()
        trad = ""
        try:
            if self._ativo and key == self.selecionada and self.tradutor and texto_parece_dialogo(texto):
                cfg = carregar_config()
                trad = self.tradutor.traduzir(texto, timeout=float(cfg.get("vn_hook_embed_wait_ms", 12000)) / 1000.0)
                if trad and not tags_preservadas(texto, trad):
                    _log(f"embed: tags diferentes, mostrando original. {texto!r} -> {trad!r}")
                    trad = ""
                if trad and cfg.get("vn_hook_embed_sem_acentos", False):
                    trad = remover_acentos(trad)
                if trad:
                    trad = quebrar_linhas(trad, int(cfg.get("vn_hook_embed_max_chars", 0) or 0))
                _log(f"EMBED [{self.tradutor.ultimo_modelo}]: {texto!r} -> {trad!r}")
                if self.on_traducao:
                    mostrar = trad or (f"(sem tradução: {self.tradutor.ultimo_erro[:120]})" if self.tradutor.ultimo_erro else "")
                    self.on_traducao(texto, mostrar)
        except Exception as erro:
            _log(f"embed falhou: {erro}")
            trad = ""
        finally:
            host.embed_reply(key, texto, trad)

    def _worker_overlay(self) -> None:
        # só a fala mais recente: se o jogador pular rápido, as antigas são descartadas
        while self._ativo:
            self._evento_fila.wait(0.5)
            self._evento_fila.clear()
            if not self._fila_overlay:
                continue
            texto = self._fila_overlay.pop()
            if not self.tradutor:
                continue
            trad = self.tradutor.traduzir(texto)
            if not trad and self.tradutor.ultimo_erro:
                trad = f"(erro na tradução: {self.tradutor.ultimo_erro[:120]})"
            if self.on_traducao and self._ativo:
                try:
                    self.on_traducao(texto, trad)
                except Exception:
                    pass
