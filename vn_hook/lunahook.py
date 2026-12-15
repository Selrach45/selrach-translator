# Ponte ctypes para o LunaHook (do LunaTranslator, GPL-3.0: https://github.com/HIllya51/LunaTranslator).
# Precisa de vn_hook/bin com LunaHost64.dll, LunaHook32.dll, LunaHook64.dll, LunaSubprocess32.exe e LunaSubprocess64.exe.
# Os callbacks rodam em threads do LunaHost e não podem bloquear.
from __future__ import annotations

import ctypes
import subprocess
import threading
from ctypes import CDLL, CFUNCTYPE, Structure, c_bool, c_char_p, c_float, c_int, c_uint, c_uint8, c_uint32, c_uint64, c_void_p, c_wchar_p
from ctypes.wintypes import DWORD, LPCWSTR
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

BIN_DIR = Path(__file__).resolve().parent / "bin"


class ThreadParam(Structure):
    _fields_ = [
        ("processId", c_uint),
        ("addr", c_uint64),
        ("ctx", c_uint64),
        ("ctx2", c_uint64),
    ]

    def key(self) -> tuple[int, int, int, int]:
        return (int(self.processId), int(self.addr), int(self.ctx), int(self.ctx2))

    @classmethod
    def from_key(cls, key: tuple[int, int, int, int]) -> "ThreadParam":
        tp = cls()
        tp.processId, tp.addr, tp.ctx, tp.ctx2 = key
        return tp


class HOSTINFO:
    Console = 0
    Warning = 1
    EmuWarning = 2
    EmuConnected = 3
    EngineType = 4


class DisplayMode:
    TRANS = 0  # só tradução
    ORI_TRANS = 1  # original + tradução
    TRANS_ORI = 2  # tradução + original
    ORI = 3  # só original


ProcessEvent = CFUNCTYPE(None, DWORD)
ThreadEventMaybeEmbed = CFUNCTYPE(None, c_wchar_p, c_char_p, ThreadParam, c_bool)
ThreadEvent = CFUNCTYPE(None, c_wchar_p, c_char_p, ThreadParam)
OutputCallback = CFUNCTYPE(None, c_wchar_p, c_char_p, ThreadParam, c_wchar_p)
HostInfoHandler = CFUNCTYPE(None, c_int, c_wchar_p)
HookInsertHandler = CFUNCTYPE(None, DWORD, c_uint64, c_wchar_p)
EmbedCallback = CFUNCTYPE(None, c_wchar_p, ThreadParam)
I18NQueryCallback = CFUNCTYPE(c_void_p, c_wchar_p)
EmuGameInfoCallback = CFUNCTYPE(None, c_wchar_p, c_wchar_p, c_wchar_p)


@dataclass
class HookThread:

    hookcode: str
    name: str
    key: tuple[int, int, int, int]
    embedable: bool = False

    @property
    def pid(self) -> int:
        return self.key[0]


class LunaHookError(RuntimeError):
    pass


def processo_e_64bit(pid: int) -> bool:
    kernel32 = ctypes.windll.kernel32
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    if not h:
        raise LunaHookError(f"Não consegui abrir o processo {pid} (rode o app como administrador se o jogo estiver como admin).")
    try:
        try:
            proc_machine = ctypes.c_ushort(0)
            native_machine = ctypes.c_ushort(0)
            if kernel32.IsWow64Process2(h, ctypes.byref(proc_machine), ctypes.byref(native_machine)):
                # proc_machine != 0 => processo WOW64 (32-bit em Windows 64-bit)
                return proc_machine.value == 0
        except AttributeError:
            pass
        wow = c_bool(False)
        kernel32.IsWow64Process(h, ctypes.byref(wow))
        return not wow.value
    finally:
        kernel32.CloseHandle(h)


class LunaHost:

    def __init__(
        self,
        on_connect: Callable[[int], None] | None = None,
        on_disconnect: Callable[[int], None] | None = None,
        on_thread_new: Callable[[HookThread], None] | None = None,
        on_thread_removed: Callable[[HookThread], None] | None = None,
        on_output: Callable[[HookThread, str], None] | None = None,
        on_info: Callable[[int, str], None] | None = None,
        on_hook_inserted: Callable[[int, int, str], None] | None = None,
        on_embed_request: Callable[[str, tuple[int, int, int, int]], None] | None = None,
        flush_delay_ms: int = 500,
        codepage: int = 932,
    ):
        dll_path = BIN_DIR / "LunaHost64.dll"
        if not dll_path.exists():
            raise LunaHookError(f"Arquivo não encontrado: {dll_path}")
        self._dll = CDLL(str(dll_path))
        self._lock = threading.Lock()
        self._threads: dict[tuple[int, int, int, int], HookThread] = {}
        self.engines: dict[int, str] = {}

        self.on_connect = on_connect
        self.on_disconnect = on_disconnect
        self.on_thread_new = on_thread_new
        self.on_thread_removed = on_thread_removed
        self.on_output = on_output
        self.on_info = on_info
        self.on_hook_inserted = on_hook_inserted
        self.on_embed_request = on_embed_request

        d = self._dll
        d.Luna_Start.argtypes = (
            ProcessEvent, ProcessEvent, ThreadEventMaybeEmbed, ThreadEvent, OutputCallback,
            HostInfoHandler, HookInsertHandler, EmbedCallback, I18NQueryCallback, EmuGameInfoCallback,
        )
        d.Luna_Start.restype = None
        d.Luna_Settings.argtypes = (c_int, c_int, c_int, c_int, c_bool)
        d.Luna_ConnectProcess.argtypes = (DWORD,)
        d.Luna_CheckIfNeedInject.argtypes = (DWORD,)
        d.Luna_CheckIfNeedInject.restype = c_bool
        d.Luna_DetachProcess.argtypes = (DWORD,)
        d.Luna_InsertHookCode.argtypes = (DWORD, LPCWSTR)
        d.Luna_InsertPCHooks.argtypes = (DWORD, c_int)
        d.Luna_RemoveHook.argtypes = (DWORD, c_uint64)
        d.Luna_SyncThread.argtypes = (ThreadParam, c_bool)
        d.Luna_UseEmbed.argtypes = (ThreadParam, c_bool)
        d.Luna_CheckIsUsingEmbed.argtypes = (ThreadParam,)
        d.Luna_CheckIsUsingEmbed.restype = c_bool
        d.Luna_EmbedCallback.argtypes = (ThreadParam, LPCWSTR, LPCWSTR)
        d.Luna_AllocString.argtypes = (c_wchar_p,)
        d.Luna_AllocString.restype = c_void_p
        d.Luna_SettingsEx.argtypes = (
            DWORD, c_uint32, c_uint8, c_bool, c_wchar_p, c_uint32, c_bool, c_bool, c_bool, c_float, c_bool, c_wchar_p,
        )

        # Mantém referência dos callbacks; se o GC coletar, o LunaHost chama memória inválida.
        self._callbacks = [
            ProcessEvent(self._cb_connect),
            ProcessEvent(self._cb_disconnect),
            ThreadEventMaybeEmbed(self._cb_thread_new),
            ThreadEvent(self._cb_thread_removed),
            OutputCallback(self._cb_output),
            HostInfoHandler(self._cb_info),
            HookInsertHandler(self._cb_hook_inserted),
            EmbedCallback(self._cb_embed),
            I18NQueryCallback(self._cb_i18n),
            EmuGameInfoCallback(self._cb_emu),
        ]
        d.Luna_Start(*self._callbacks)
        d.Luna_ResetLang()
        # flushDelay: tempo sem novos caracteres para considerar a frase completa.
        d.Luna_Settings(int(flush_delay_ms), int(codepage), 3000, 1000000, False)

    @staticmethod
    def _safe(fn, *args):
        if fn is None:
            return
        try:
            fn(*args)
        except Exception as erro:  # nunca deixar exceção atravessar o callback C
            print(f"[LunaHook] handler falhou: {erro!r}")

    def _cb_connect(self, pid):
        self._safe(self.on_connect, int(pid))

    def _cb_disconnect(self, pid):
        with self._lock:
            for k in [k for k in self._threads if k[0] == pid]:
                self._threads.pop(k, None)
        self._safe(self.on_disconnect, int(pid))

    def _cb_thread_new(self, hookcode, name, tp, embedable):
        th = HookThread(hookcode or "", (name or b"").decode("utf-8", "replace"), tp.key(), bool(embedable))
        with self._lock:
            self._threads[th.key] = th
        self._safe(self.on_thread_new, th)

    def _cb_thread_removed(self, hookcode, name, tp):
        with self._lock:
            th = self._threads.pop(tp.key(), None)
        if th is not None:
            self._safe(self.on_thread_removed, th)

    def _cb_output(self, hookcode, name, tp, text):
        key = tp.key()
        with self._lock:
            th = self._threads.get(key)
        if th is None:
            th = HookThread(hookcode or "", (name or b"").decode("utf-8", "replace"), key)
        self._safe(self.on_output, th, text or "")

    def _cb_info(self, kind, text):
        self._safe(self.on_info, int(kind), text or "")

    def _cb_hook_inserted(self, pid, addr, hookcode):
        self._safe(self.on_hook_inserted, int(pid), int(addr), hookcode or "")

    def _cb_embed(self, text, tp):
        # O jogo fica esperando (até `waittime`) a resposta via embed_reply().
        if self.on_embed_request is None:
            self.embed_reply(tp.key(), text or "", "")
            return
        self._safe(self.on_embed_request, text or "", tp.key())

    def _cb_i18n(self, text):
        return self._dll.Luna_AllocString(text or "")

    def _cb_emu(self, _id, title, version):
        pass

    def threads(self) -> list[HookThread]:
        with self._lock:
            return list(self._threads.values())

    def attach(self, pid: int, timeout: float = 30.0) -> None:
        pid = int(pid)
        self._dll.Luna_ConnectProcess(pid)
        if not self._dll.Luna_CheckIfNeedInject(pid):
            return
        is64 = processo_e_64bit(pid)
        bits = "64" if is64 else "32"
        exe = BIN_DIR / f"LunaSubprocess{bits}.exe"
        dll = BIN_DIR / f"LunaHook{bits}.dll"
        for f in (exe, dll):
            if not f.exists():
                raise LunaHookError(f"Arquivo não encontrado: {f}")
        try:
            ret = subprocess.run(
                [str(exe), "dllinject", str(pid), str(dll)],
                timeout=timeout,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            ).returncode
        except subprocess.TimeoutExpired:
            ret = 0
        if ret:
            return
        # Jogo rodando como admin (ou proteção do antivírus): tenta injetar elevado.
        params = subprocess.list2cmdline(["dllinject", str(pid), str(dll)])
        r = ctypes.windll.shell32.ShellExecuteW(None, "runas", str(exe), params, None, 0)
        if r <= 32:
            raise LunaHookError(
                "Não consegui injetar o hook no jogo. Se o Windows Defender bloqueou, adicione a pasta "
                f"{BIN_DIR} como exclusão; se o jogo roda como administrador, abra o tradutor como administrador."
            )

    def detach(self, pid: int) -> None:
        self._dll.Luna_DetachProcess(int(pid))

    def insert_hook_code(self, pid: int, hookcode: str) -> None:
        self._dll.Luna_InsertHookCode(int(pid), hookcode)

    def sync_thread(self, key: tuple[int, int, int, int], selected: bool) -> None:
        self._dll.Luna_SyncThread(ThreadParam.from_key(key), bool(selected))

    def use_embed(self, key: tuple[int, int, int, int], use: bool) -> None:
        self._dll.Luna_UseEmbed(ThreadParam.from_key(key), bool(use))

    def is_using_embed(self, key: tuple[int, int, int, int]) -> bool:
        return bool(self._dll.Luna_CheckIsUsingEmbed(ThreadParam.from_key(key)))

    def embed_reply(self, key: tuple[int, int, int, int], original: str, translation: str) -> None:
        # tradução vazia faz o jogo mostrar o original
        self._dll.Luna_EmbedCallback(ThreadParam.from_key(key), original, translation or "")

    def embed_settings(
        self,
        pid: int,
        wait_ms: int = 10000,
        display_mode: int = DisplayMode.TRANS,
        font_family: str = "",
        clear_text: bool = False,
        font_scale: float | None = None,
    ) -> None:
        self._dll.Luna_SettingsEx(
            int(pid),
            int(wait_ms),
            2,  # DEFAULT_CHARSET (não alterado)
            False,
            font_family or "",
            int(display_mode),
            True,  # ignora texto durante fast-skip
            bool(clear_text),
            font_scale is not None,
            float(font_scale or 1.0),
            True,  # tenta VEH hook quando necessário
            "",
        )
