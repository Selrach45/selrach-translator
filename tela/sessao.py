from __future__ import annotations

import threading
import time
from typing import Callable

from PIL import Image, ImageGrab, ImageStat

from config import carregar_config
from tela import visao


def capturar(rect: tuple[int, int, int, int]) -> Image.Image:
    return ImageGrab.grab(bbox=tuple(int(v) for v in rect), all_screens=True)


def area_vazia(img: Image.Image) -> bool:
    return max(ImageStat.Stat(img.convert("L").resize((160, 48))).stddev) < 6.0


class SessaoTela:
    """Diálogo automático, tela inteira sob demanda e menus traduzidos por cima dos botões."""

    def __init__(
        self,
        perfil: visao.PerfilJogo,
        area_dialogo: tuple[int, int, int, int] | None,
        on_resultado: Callable[[visao.Resultado, str], None],
        on_status: Callable[[str], None] = lambda _m: None,
    ):
        self.perfil = perfil
        self.area = area_dialogo
        self.on_resultado = on_resultado
        self.on_status = on_status
        self._ativo = threading.Event()
        self._ocupado = threading.Lock()
        self.pausado = False
        self.menus_ativo = False

    def iniciar(self) -> None:
        self._ativo.set()
        if self.area:
            threading.Thread(target=self._loop_dialogo, daemon=True).start()

    def parar(self) -> None:
        self.menus_ativo = False
        self._ativo.clear()

    @property
    def ativo(self) -> bool:
        return self._ativo.is_set()

    def _loop_dialogo(self) -> None:
        cfg = carregar_config()
        intervalo = float(cfg.get("tela_intervalo", 0.3))
        estaveis_min = int(cfg.get("tela_estavel", 2))
        limiar = float(cfg.get("tela_limiar_mudanca", 4.0))
        ultima = traduzida = None
        estavel = 0
        while self._ativo.is_set():
            time.sleep(intervalo)
            if self.pausado:
                continue
            try:
                img = capturar(self.area)
            except Exception as erro:
                self.on_status(f"Não consegui capturar a tela: {erro}")
                time.sleep(2)
                continue
            sig = visao.assinatura(img)
            # texto sendo "digitado" muda a cada quadro: só traduz quando parar
            estavel = estavel + 1 if visao.diferenca(sig, ultima) < limiar else 0
            ultima = sig
            if estavel < estaveis_min or visao.diferenca(sig, traduzida) < limiar:
                continue
            traduzida = sig
            if not area_vazia(img):
                self._traduzir(img, "dialogo")

    def traduzir_retangulo(self, rect: tuple[int, int, int, int]) -> None:
        def tarefa():
            try:
                img = capturar(rect)
            except Exception as erro:
                self.on_status(f"Não consegui capturar a tela: {erro}")
                return
            self._traduzir(img, "tela")

        threading.Thread(target=tarefa, daemon=True).start()

    def iniciar_menus(self, obter_rect: Callable[[], tuple | None], on_rotulos: Callable[[tuple, list, str], None]) -> None:
        self.menus_ativo = True
        threading.Thread(target=self._loop_menus, args=(obter_rect, on_rotulos), daemon=True).start()

    def parar_menus(self) -> None:
        self.menus_ativo = False

    def _loop_menus(self, obter_rect, on_rotulos) -> None:
        from tela import menus

        cfg = carregar_config()
        intervalo = float(cfg.get("tela_menus_intervalo", 0.8))
        limiar = float(cfg.get("tela_menus_limiar", 3.0))
        limiar_tela = float(cfg.get("tela_menus_limiar_tela", 14.0))
        try:
            menus.carregar_ocr(log=self.on_status)
        except Exception as erro:
            self.on_status(f"OCR indisponível: {erro}")
            self.menus_ativo = False
            return
        desenhada = anterior = textos_desenhados = None
        caixas: list[tuple[int, int, int, int]] = []
        primeira = True

        def sig_textos(img):
            # compara só onde havia texto, assim personagem animado no fundo não força releitura
            partes = [img.crop(c).convert("L").resize((32, 8)).tobytes() for c in caixas[:40]]
            return b"".join(partes) or None

        while self._ativo.is_set() and self.menus_ativo:
            rect = obter_rect()
            if not rect:
                time.sleep(intervalo)
                continue
            try:
                img = capturar(rect)
            except Exception:
                time.sleep(intervalo)
                continue
            sig = visao.assinatura(img)
            st = sig_textos(img)
            mudou = visao.diferenca(sig, desenhada) >= limiar_tela or (
                st is not None and visao.diferenca(st, textos_desenhados) >= limiar * 3)
            parado = visao.diferenca(sig, anterior) < limiar_tela * 0.5
            anterior = sig
            if primeira or (mudou and parado):
                primeira = False
                desenhada = sig
                t0 = time.time()
                rotulos = menus.ler(img)
                caixas = [(max(0, r.x1), max(0, r.y1), r.x2, r.y2) for r in rotulos]
                caixas = [c for c in caixas if c[2] > c[0] + 2 and c[3] > c[1] + 2]
                textos_desenhados = sig_textos(img)
                for r in rotulos:
                    r.x1 += rect[0]
                    r.x2 += rect[0]
                    r.y1 += rect[1]
                    r.y2 += rect[1]
                do_dic, novos, fonte = menus.traduzir_rotulos(rotulos, self.perfil)
                info = f"{len(rotulos)} textos em {time.time() - t0:.1f}s, {do_dic} do dicionário"
                if novos:
                    info += f", {novos} novos via {fonte}"
                if self.menus_ativo:
                    on_rotulos(rect, rotulos, info)
            elif mudou:
                on_rotulos(rect, [], "")
            time.sleep(intervalo)

    def _traduzir(self, img: Image.Image, modo: str) -> None:
        with self._ocupado:
            if modo == "tela":
                self.on_status("Lendo a tela inteira...")
            res = visao.traduzir(img, self.perfil, modo)
        if res.erro:
            self.on_status(f"A tradução falhou: {res.erro}")
        self.on_resultado(res, modo)
