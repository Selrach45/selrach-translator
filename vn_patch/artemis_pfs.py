# Arquivos .pfs (pf8) da engine Artemis, o mesmo formato que o GARbro abre.
#   "pf8" | uint32 tamanho do índice | índice | dados
#   índice: uint32 qtd e, por arquivo, uint32 tamanho do nome, nome, uint32 0, uint32 offset, uint32 tamanho,
#   seguido da tabela com a posição de cada campo de offset.
#   Os dados são XOR com SHA1(índice), repetindo os 20 bytes desde o começo de cada arquivo.
# A engine carrega jogo.pfs, depois jogo.pfs.000, .001... e o arquivo mais novo vence. Por isso o patch
# é um .pfs separado só com os scripts traduzidos, e os arquivos originais nunca são alterados.
from __future__ import annotations

import hashlib
import struct
from dataclasses import dataclass
from pathlib import Path


@dataclass
class EntradaPfs:
    nome: str
    offset: int
    tamanho: int


def _xor(dados: bytes, chave: bytes) -> bytes:
    if not dados:
        return dados
    k = (chave * (len(dados) // len(chave) + 1))[: len(dados)]
    return (int.from_bytes(dados, "little") ^ int.from_bytes(k, "little")).to_bytes(len(dados), "little")


def _decodificar_nome(raw: bytes) -> str:
    for enc in ("utf-8", "cp932"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            pass
    return raw.decode("utf-8", "replace")


class ArquivoPfs:
    def __init__(self, caminho: str | Path):
        self.caminho = Path(caminho)
        with open(self.caminho, "rb") as f:
            assinatura = f.read(3)
            if assinatura[:2] != b"pf":
                raise ValueError(f"{self.caminho.name} não é um arquivo PFS")
            self.versao = chr(assinatura[2])
            if self.versao != "8":
                raise ValueError(f"PFS versão pf{self.versao} ainda não suportada (só pf8)")
            (tam_indice,) = struct.unpack("<I", f.read(4))
            indice = f.read(tam_indice)
        self.chave = hashlib.sha1(indice).digest()
        (n,) = struct.unpack_from("<I", indice, 0)
        pos = 4
        self.entradas: list[EntradaPfs] = []
        for _ in range(n):
            (ln,) = struct.unpack_from("<I", indice, pos)
            pos += 4
            nome = _decodificar_nome(indice[pos : pos + ln])
            pos += ln
            _zero, off, tam = struct.unpack_from("<III", indice, pos)
            pos += 12
            self.entradas.append(EntradaPfs(nome.replace("/", "\\"), off, tam))
        self._por_nome = {e.nome.lower(): e for e in self.entradas}

    def ler(self, nome_ou_entrada: str | EntradaPfs) -> bytes:
        e = nome_ou_entrada if isinstance(nome_ou_entrada, EntradaPfs) else self._por_nome[nome_ou_entrada.replace("/", "\\").lower()]
        with open(self.caminho, "rb") as f:
            f.seek(e.offset)
            return _xor(f.read(e.tamanho), self.chave)

    def __contains__(self, nome: str) -> bool:
        return nome.replace("/", "\\").lower() in self._por_nome


def escrever_pfs(destino: str | Path, arquivos: dict[str, bytes]) -> None:
    """Cria um .pfs com os arquivos dados (nome com barra invertida -> conteúdo)."""
    itens = sorted(arquivos.items(), key=lambda kv: kv[0].lower())
    nomes = [n.replace("/", "\\").encode("utf-8") for n, _ in itens]

    # Tamanho do índice: contagem + entradas + tabela de offsets.
    tam_entradas = 4 + sum(4 + len(nb) + 12 for nb in nomes)
    n_tabela = len(itens) + 1
    tam_tabela = 4 + 8 * n_tabela + 4  # uint32 qtd, uint64 por item, uint32 offset da tabela
    tam_indice = tam_entradas + tam_tabela
    inicio_dados = 7 + tam_indice

    indice = bytearray()
    indice += struct.pack("<I", len(itens))
    pos_offsets: list[int] = []
    offset = inicio_dados
    for nb, (_n, dados) in zip(nomes, itens):
        indice += struct.pack("<I", len(nb)) + nb
        # Posição do campo offset contada a partir do fim do contador de arquivos
        # (conferido byte a byte contra os .pfs originais do jogo).
        pos_offsets.append(len(indice))
        indice += struct.pack("<III", 0, offset, len(dados))
        offset += len(dados)
    # Tabela de posições dos campos de offset (formato usado pelas ferramentas Artemis).
    pos_tabela = len(indice)
    indice += struct.pack("<I", n_tabela)
    for p in pos_offsets:
        indice += struct.pack("<Q", p)
    indice += struct.pack("<Q", 0)
    indice += struct.pack("<I", pos_tabela)
    assert len(indice) == tam_indice, (len(indice), tam_indice)

    chave = hashlib.sha1(bytes(indice)).digest()
    with open(destino, "wb") as f:
        f.write(b"pf8" + struct.pack("<I", len(indice)) + bytes(indice))
        for _n, dados in itens:
            f.write(_xor(dados, chave))
