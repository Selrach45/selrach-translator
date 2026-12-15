"""Uso pela linha de comando:
    python -m vn_patch extrair  "<pasta do jogo>"
    python -m vn_patch nomes    "<pasta do jogo>"
    python -m vn_patch traduzir "<pasta do jogo>" [--lotes N] [--continuar]
    python -m vn_patch revisar  "<pasta do jogo>" [--largura 50]
    python -m vn_patch aplicar  "<pasta do jogo>" [--largura 50]
    python -m vn_patch remover  "<pasta do jogo>"
    python -m vn_patch status   "<pasta do jogo>"
"""
from __future__ import annotations

import argparse
import sys

from vn_patch.artemis import JogoArtemis
from vn_patch.lote import Projeto, SemCota, revisar, sugerir_nomes, traduzir_projeto


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="vn_patch")
    ap.add_argument("acao", choices=["extrair", "nomes", "traduzir", "revisar", "aplicar", "remover", "status"])
    ap.add_argument("pasta")
    ap.add_argument("--lotes", type=int, default=None)
    ap.add_argument("--largura", type=int, default=50)
    ap.add_argument("--titulo", default="")
    ap.add_argument("--continuar", action="store_true", help="espera a cota voltar em vez de parar")
    a = ap.parse_args(argv)

    jogo = JogoArtemis(a.pasta)
    proj = Projeto(jogo.base.stem)
    titulo = a.titulo or jogo.pasta.name

    if a.acao == "extrair":
        falas = jogo.extrair()
        proj.definir_falas(falas)
        print(f"{len(falas)} falas extraídas em {proj.pasta}")
    elif a.acao == "nomes":
        for jp, pt in sugerir_nomes(proj, titulo).items():
            print(f"  {jp} = {pt}")
        print(f"Revise em {proj.pasta / 'glossario.json'}")
    elif a.acao == "traduzir":
        try:
            n = traduzir_projeto(proj, titulo, limite_lotes=a.lotes, continuar_sozinho=a.continuar)
        except SemCota as e:
            print(e)
            return 2
        print(f"{n} falas traduzidas.")
    elif a.acao == "revisar":
        for categoria, ids in revisar(proj, a.largura).items():
            print(f"{categoria}: {len(ids)}")
    elif a.acao == "aplicar":
        destino, falas, scripts = jogo.aplicar(proj.traducoes, proj.glossario.get("nomes", {}), largura=a.largura)
        print(f"Patch gravado em {destino} ({falas} falas em {scripts} scripts)")
    elif a.acao == "remover":
        print("Patch removido." if jogo.remover_patch() else "Nenhum patch deste app encontrado.")
    elif a.acao == "status":
        feitos, total = proj.progresso()
        print(f"{feitos}/{total} falas traduzidas; patch: {jogo.nome_patch}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
