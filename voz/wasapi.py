# Captura WASAPI em loopback (o que está tocando) feita direto com ctypes/COM.
from __future__ import annotations

import ctypes
import time
from ctypes import POINTER, byref, c_float, c_int16, c_uint32, c_void_p, c_wchar_p, cast, sizeof
from ctypes import wintypes as wt
from dataclasses import dataclass

import numpy as np

ole32 = ctypes.OleDLL("ole32")
CLSCTX_ALL = 0x17
COINIT_MULTITHREADED = 0x0
eRender, eCapture = 0, 1
eConsole = 0
DEVICE_STATE_ACTIVE = 1
AUDCLNT_SHAREMODE_SHARED = 0
AUDCLNT_STREAMFLAGS_LOOPBACK = 0x00020000
AUDCLNT_BUFFERFLAGS_SILENT = 0x2
STGM_READ = 0
WAVE_FORMAT_IEEE_FLOAT = 3
WAVE_FORMAT_PCM = 1
WAVE_FORMAT_EXTENSIBLE = 0xFFFE


class GUID(ctypes.Structure):
    _fields_ = [("Data1", wt.DWORD), ("Data2", wt.WORD), ("Data3", wt.WORD), ("Data4", ctypes.c_ubyte * 8)]

    @classmethod
    def de(cls, s: str) -> "GUID":
        g = cls()
        ole32.CLSIDFromString(c_wchar_p(s), byref(g))
        return g


CLSID_MMDeviceEnumerator = GUID.de("{BCDE0395-E52F-467C-8E3D-C4579291692E}")
IID_IMMDeviceEnumerator = GUID.de("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
IID_IAudioClient = GUID.de("{1CB9AD4C-DBFA-4c32-B178-C2F568A703B2}")
IID_IAudioCaptureClient = GUID.de("{C8ADBD64-E71E-48a0-A4DE-185C395CD317}")


class PROPERTYKEY(ctypes.Structure):
    _fields_ = [("fmtid", GUID), ("pid", wt.DWORD)]


PKEY_Device_FriendlyName = PROPERTYKEY(GUID.de("{a45c254e-df1c-4efd-8020-67d146a850e0}"), 14)


class PROPVARIANT(ctypes.Structure):
    _fields_ = [("vt", wt.USHORT), ("r1", wt.USHORT), ("r2", wt.USHORT), ("r3", wt.USHORT), ("val", c_void_p), ("pad", c_void_p)]


class WAVEFORMATEX(ctypes.Structure):
    _pack_ = 1  # mmreg.h declara sem padding
    _fields_ = [
        ("wFormatTag", wt.WORD), ("nChannels", wt.WORD), ("nSamplesPerSec", wt.DWORD),
        ("nAvgBytesPerSec", wt.DWORD), ("nBlockAlign", wt.WORD), ("wBitsPerSample", wt.WORD), ("cbSize", wt.WORD),
    ]


class WAVEFORMATEXTENSIBLE(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("Format", WAVEFORMATEX), ("Samples", wt.WORD), ("dwChannelMask", wt.DWORD), ("SubFormat", GUID)]


def _metodo(obj: c_void_p, indice: int, *argtypes):
    vtbl = cast(obj, POINTER(POINTER(c_void_p)))[0]
    proto = ctypes.WINFUNCTYPE(ctypes.HRESULT, c_void_p, *argtypes)
    fn = proto(vtbl[indice])
    return lambda *a: fn(obj, *a)


def _release(obj: c_void_p) -> None:
    if obj:
        vtbl = cast(obj, POINTER(POINTER(c_void_p)))[0]
        ctypes.WINFUNCTYPE(wt.ULONG, c_void_p)(vtbl[2])(obj)


_com_iniciado = set()


def _iniciar_com() -> None:
    import threading

    tid = threading.get_ident()
    if tid in _com_iniciado:
        return
    try:
        ole32.CoInitializeEx(None, COINIT_MULTITHREADED)
    except OSError:
        pass  # já iniciado em outro modo (ex.: thread de UI): segue funcionando
    _com_iniciado.add(tid)


def _enumerador() -> c_void_p:
    _iniciar_com()
    enum = c_void_p()
    ole32.CoCreateInstance(byref(CLSID_MMDeviceEnumerator), None, CLSCTX_ALL, byref(IID_IMMDeviceEnumerator), byref(enum))
    return enum


def _nome_device(dev: c_void_p) -> str:
    store = c_void_p()
    _metodo(dev, 4, wt.DWORD, POINTER(c_void_p))(STGM_READ, byref(store))  # OpenPropertyStore
    pv = PROPVARIANT()
    _metodo(store, 5, POINTER(PROPERTYKEY), POINTER(PROPVARIANT))(byref(PKEY_Device_FriendlyName), byref(pv))  # GetValue
    nome = ctypes.wstring_at(pv.val) if pv.val else ""
    ole32.PropVariantClear(byref(pv))
    _release(store)
    return nome


@dataclass
class Dispositivo:
    nome: str
    padrao: bool = False


def _listar(fluxo: int) -> list[Dispositivo]:
    enum = _enumerador()
    try:
        colecao = c_void_p()
        _metodo(enum, 3, ctypes.c_int, wt.DWORD, POINTER(c_void_p))(fluxo, DEVICE_STATE_ACTIVE, byref(colecao))  # EnumAudioEndpoints
        n = c_uint32()
        _metodo(colecao, 3, POINTER(c_uint32))(byref(n))  # GetCount
        padrao = ""
        try:
            d = c_void_p()
            _metodo(enum, 4, ctypes.c_int, ctypes.c_int, POINTER(c_void_p))(fluxo, eConsole, byref(d))  # GetDefaultAudioEndpoint
            padrao = _nome_device(d)
            _release(d)
        except OSError:
            pass
        out = []
        for i in range(n.value):
            d = c_void_p()
            _metodo(colecao, 4, wt.UINT, POINTER(c_void_p))(i, byref(d))  # Item
            nome = _nome_device(d)
            _release(d)
            out.append(Dispositivo(nome, nome == padrao))
        _release(colecao)
        return out
    finally:
        _release(enum)


def listar_saidas() -> list[Dispositivo]:
    return _listar(eRender)


def listar_entradas() -> list[Dispositivo]:
    return _listar(eCapture)


def _achar(fluxo: int, nome: str | None) -> c_void_p:
    enum = _enumerador()
    try:
        if not nome:
            d = c_void_p()
            _metodo(enum, 4, ctypes.c_int, ctypes.c_int, POINTER(c_void_p))(fluxo, eConsole, byref(d))
            return d
        colecao = c_void_p()
        _metodo(enum, 3, ctypes.c_int, wt.DWORD, POINTER(c_void_p))(fluxo, DEVICE_STATE_ACTIVE, byref(colecao))
        n = c_uint32()
        _metodo(colecao, 3, POINTER(c_uint32))(byref(n))
        alvo = nome.lower()
        achado = None
        for i in range(n.value):
            d = c_void_p()
            _metodo(colecao, 4, wt.UINT, POINTER(c_void_p))(i, byref(d))
            nd = _nome_device(d).lower()
            if achado is None and (nd == alvo or alvo in nd):
                achado = d
            else:
                _release(d)
        _release(colecao)
        if achado is None:
            raise LookupError(f"Dispositivo não encontrado: {nome}")
        return achado
    finally:
        _release(enum)


IID_IActivateCompletionHandler = GUID.de("{41D949AB-9862-444A-80F6-C261334DA5EB}")
IID_IAgileObject = GUID.de("{94ea2b94-e9cc-49e0-c0ff-ee64ca8f5b90}")
IID_IUnknown = GUID.de("{00000000-0000-0000-C000-000000000046}")
VT_BLOB = 65
AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM = 0x80000000
AUDCLNT_STREAMFLAGS_SRC_DEFAULT_QUALITY = 0x08000000


class _ActivationParams(ctypes.Structure):
    _fields_ = [("ActivationType", wt.DWORD), ("TargetProcessId", wt.DWORD), ("ProcessLoopbackMode", wt.DWORD)]


class _Blob(ctypes.Structure):
    _fields_ = [("cbSize", wt.ULONG), ("pBlobData", c_void_p)]


class _PropVariantBlob(ctypes.Structure):
    _fields_ = [("vt", wt.USHORT), ("r1", wt.USHORT), ("r2", wt.USHORT), ("r3", wt.USHORT), ("blob", _Blob)]


def _guid_igual(a, b: GUID) -> bool:
    return bytes(a) == bytes(b)


class _CompletionHandler:
    # objeto COM mínimo: IActivateAudioInterfaceCompletionHandler + IAgileObject

    def __init__(self):
        import threading

        self.evento = threading.Event()
        QI = ctypes.WINFUNCTYPE(ctypes.HRESULT, c_void_p, POINTER(GUID), POINTER(c_void_p))
        AR = ctypes.WINFUNCTYPE(wt.ULONG, c_void_p)
        AC = ctypes.WINFUNCTYPE(ctypes.HRESULT, c_void_p, c_void_p)
        self._fns = [QI(self._qi), AR(lambda _s: 1), AR(lambda _s: 1), AC(self._completed)]
        self._vtbl = (c_void_p * 4)(*[cast(f, c_void_p) for f in self._fns])
        self._obj = (c_void_p * 1)(cast(self._vtbl, c_void_p))
        self.ptr = cast(self._obj, c_void_p)

    def _qi(self, this, riid, ppv):
        g = riid.contents
        if _guid_igual(g, IID_IUnknown) or _guid_igual(g, IID_IActivateCompletionHandler) or _guid_igual(g, IID_IAgileObject):
            ppv[0] = this
            return 0
        ppv[0] = None
        return 0x80004002  # E_NOINTERFACE

    def _completed(self, _this, _op):
        self.evento.set()
        return 0


def pid_raiz(nome_exe: str) -> int | None:
    # processo principal: o Discord.exe cujo pai não é outro Discord.exe
    import subprocess

    saida = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         f"Get-CimInstance Win32_Process -Filter \"Name='{nome_exe}'\" | ForEach-Object {{ \"$($_.ProcessId) $($_.ParentProcessId)\" }}"],
        capture_output=True, text=True, timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ).stdout.split()
    pares = [(int(saida[i]), int(saida[i + 1])) for i in range(0, len(saida) - 1, 2)]
    pids = {p for p, _ in pares}
    for p, pai in pares:
        if pai not in pids:
            return p
    return pares[0][0] if pares else None


class CapturaProcesso:
    # só o áudio de um processo e dos filhos dele (Windows 10 2004 ou mais novo)

    def __init__(self, pid: int, taxa: int = 48000, bloco_ms: int = 20):
        self.pid = int(pid)
        self.taxa = taxa
        self.canais = 2
        self.bloco_ms = bloco_ms
        self._client = self._capture = None

    def __enter__(self):
        self.abrir()
        return self

    def __exit__(self, *_):
        self.fechar()

    def abrir(self) -> None:
        _iniciar_com()
        params = _ActivationParams(1, self.pid, 0)  # PROCESS_LOOPBACK, incluir árvore de processos
        pv = _PropVariantBlob(VT_BLOB, 0, 0, 0, _Blob(sizeof(params), cast(byref(params), c_void_p)))
        handler = _CompletionHandler()
        op = c_void_p()
        mmdev = ctypes.OleDLL("mmdevapi")
        mmdev.ActivateAudioInterfaceAsync(
            c_wchar_p("VAD\\Process_Loopback"), byref(IID_IAudioClient), byref(pv), handler.ptr, byref(op)
        )
        if not handler.evento.wait(5):
            raise RuntimeError("Windows não respondeu à captura por processo (requer Windows 10 2004 ou mais novo).")
        hr = ctypes.HRESULT()
        unk = c_void_p()
        _metodo(op, 3, POINTER(ctypes.HRESULT), POINTER(c_void_p))(byref(hr), byref(unk))  # GetActivateResult
        _release(op)
        self._handler = handler
        self._client = unk
        fmt = WAVEFORMATEX(WAVE_FORMAT_PCM, self.canais, self.taxa, self.taxa * 4, 4, 16, 0)
        self._float, self._bits = False, 16
        _metodo(unk, 3, ctypes.c_int, wt.DWORD, ctypes.c_longlong, ctypes.c_longlong, c_void_p, c_void_p)(
            AUDCLNT_SHAREMODE_SHARED,
            AUDCLNT_STREAMFLAGS_LOOPBACK | AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM | AUDCLNT_STREAMFLAGS_SRC_DEFAULT_QUALITY,
            ctypes.c_longlong(200 * 10000), 0, byref(fmt), None,
        )
        cap = c_void_p()
        _metodo(unk, 14, POINTER(GUID), POINTER(c_void_p))(byref(IID_IAudioCaptureClient), byref(cap))
        self._capture = cap
        self._get_buffer = _metodo(cap, 3, POINTER(c_void_p), POINTER(c_uint32), POINTER(wt.DWORD), c_void_p, c_void_p)
        self._release_buffer = _metodo(cap, 4, c_uint32)
        self._next_size = _metodo(cap, 5, POINTER(c_uint32))
        _metodo(unk, 10)()  # Start

    def ler(self) -> np.ndarray:
        return CapturaLoopback.ler(self)  # mesmo formato de leitura

    def fechar(self) -> None:
        try:
            if self._client:
                _metodo(self._client, 11)()
        except OSError:
            pass
        for obj in (self._capture, self._client):
            _release(obj)
        self._client = self._capture = None


class CapturaLoopback:

    def __init__(self, saida: str | None = None, bloco_ms: int = 20):
        self.saida = saida
        self.bloco_ms = bloco_ms
        self.taxa = 48000
        self.canais = 2
        self._dev = self._client = self._capture = None

    def __enter__(self):
        self.abrir()
        return self

    def __exit__(self, *_):
        self.fechar()

    def abrir(self) -> None:
        self._dev = _achar(eRender, self.saida)
        client = c_void_p()
        _metodo(self._dev, 3, POINTER(GUID), wt.DWORD, c_void_p, POINTER(c_void_p))(byref(IID_IAudioClient), CLSCTX_ALL, None, byref(client))  # Activate
        self._client = client
        pfmt = c_void_p()
        _metodo(client, 8, POINTER(c_void_p))(byref(pfmt))  # GetMixFormat
        fmt = cast(pfmt, POINTER(WAVEFORMATEX)).contents
        self.taxa = int(fmt.nSamplesPerSec)
        self.canais = int(fmt.nChannels)
        self._bits = int(fmt.wBitsPerSample)
        tag = fmt.wFormatTag
        if tag == WAVE_FORMAT_EXTENSIBLE:
            ext = cast(pfmt, POINTER(WAVEFORMATEXTENSIBLE)).contents
            self._float = ext.SubFormat.Data1 == WAVE_FORMAT_IEEE_FLOAT
        else:
            self._float = tag == WAVE_FORMAT_IEEE_FLOAT
        duracao = ctypes.c_longlong(200 * 10000)  # 200 ms de buffer (unidades de 100 ns)
        _metodo(client, 3, ctypes.c_int, wt.DWORD, ctypes.c_longlong, ctypes.c_longlong, c_void_p, c_void_p)(
            AUDCLNT_SHAREMODE_SHARED, AUDCLNT_STREAMFLAGS_LOOPBACK, duracao, 0, pfmt, None
        )  # Initialize
        ole32.CoTaskMemFree(pfmt)
        cap = c_void_p()
        _metodo(client, 14, POINTER(GUID), POINTER(c_void_p))(byref(IID_IAudioCaptureClient), byref(cap))  # GetService
        self._capture = cap
        self._get_buffer = _metodo(cap, 3, POINTER(c_void_p), POINTER(c_uint32), POINTER(wt.DWORD), c_void_p, c_void_p)
        self._release_buffer = _metodo(cap, 4, c_uint32)
        self._next_size = _metodo(cap, 5, POINTER(c_uint32))
        _metodo(client, 10)()  # Start

    def ler(self) -> np.ndarray:
        # espera ~bloco_ms e devolve o áudio novo em float32 mono
        time.sleep(self.bloco_ms / 1000.0)
        partes = []
        n = c_uint32()
        while True:
            self._next_size(byref(n))
            if n.value == 0:
                break
            dados = c_void_p()
            frames = c_uint32()
            flags = wt.DWORD()
            self._get_buffer(byref(dados), byref(frames), byref(flags), None, None)
            qtd = frames.value * self.canais
            if flags.value & AUDCLNT_BUFFERFLAGS_SILENT or not dados.value:
                arr = np.zeros(qtd, dtype=np.float32)
            elif self._float:
                arr = np.ctypeslib.as_array(cast(dados, POINTER(c_float)), shape=(qtd,)).copy()
            elif self._bits == 16:
                arr = np.ctypeslib.as_array(cast(dados, POINTER(c_int16)), shape=(qtd,)).astype(np.float32) / 32768.0
            else:
                arr = np.ctypeslib.as_array(cast(dados, POINTER(ctypes.c_int32)), shape=(qtd,)).astype(np.float32) / 2147483648.0
            self._release_buffer(frames.value)
            partes.append(arr)
        # Quando nada está tocando, o loopback não entrega pacotes: devolve silêncio do tamanho do bloco.
        if not partes:
            return np.zeros(int(self.taxa * self.bloco_ms / 1000), dtype=np.float32)
        audio = np.concatenate(partes)
        quadro = audio.reshape(-1, self.canais)
        return quadro[:, : min(2, self.canais)].mean(axis=1)

    def fechar(self) -> None:
        try:
            if self._client:
                _metodo(self._client, 11)()  # Stop
        except OSError:
            pass
        for obj in (self._capture, self._client, self._dev):
            _release(obj)
        self._dev = self._client = self._capture = None
