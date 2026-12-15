# Parser mínimo das tabelas Lua dos scripts .ast. Guarda onde cada tabela começa e termina
# no texto, para o patch trocar só os diálogos e deixar o resto do arquivo igual.
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Union


class Ident(str):
    # nome solto no Lua (true, false, nil ou variável)
    pass


@dataclass
class Tabela:
    inicio: int
    fim: int
    posicionais: list["Valor"] = field(default_factory=list)
    chaves: dict[Any, "Valor"] = field(default_factory=dict)
    ordem: list[tuple[str, Any]] = field(default_factory=list)

    def get(self, k, default=None):
        return self.chaves.get(k, default)

    @property
    def tag(self) -> str | None:
        # primeiro elemento de tags como {"rt2"} ou {"txruby", text=...}
        if self.posicionais and isinstance(self.posicionais[0], str) and not isinstance(self.posicionais[0], Ident):
            return self.posicionais[0]
        return None


Valor = Union[str, float, int, Ident, Tabela]

_TOKEN = re.compile(
    r"""
    (?P<ws>\s+|--\[\[.*?\]\]|--[^\n]*)
  | (?P<str>"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')
  | (?P<num>-?(?:0x[0-9a-fA-F]+|\d+\.?\d*(?:[eE][-+]?\d+)?|\.\d+))
  | (?P<id>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<sym>[{}=,;\[\]])
    """,
    re.S | re.X,
)

_ESC = {"n": "\n", "t": "\t", "r": "\r", '"': '"', "'": "'", "\\": "\\", "a": "\a", "b": "\b", "f": "\f", "v": "\v"}


def _unescape(s: str) -> str:
    out = []
    i = 0
    while i < len(s):
        c = s[i]
        if c == "\\" and i + 1 < len(s):
            n = s[i + 1]
            if n in _ESC:
                out.append(_ESC[n])
                i += 2
                continue
            if n.isdigit():
                m = re.match(r"\d{1,3}", s[i + 1 :])
                out.append(chr(int(m.group(0))))
                i += 1 + len(m.group(0))
                continue
            if n == "\n":
                out.append("\n")
                i += 2
                continue
        out.append(c)
        i += 1
    return "".join(out)


def lua_str(s: str) -> str:
    s = s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\r", "")
    return f'"{s}"'


class _Parser:
    def __init__(self, texto: str):
        self.t = texto
        self.toks: list[tuple[str, str, int, int]] = []
        pos = 0
        for m in _TOKEN.finditer(texto):
            if m.start() != pos:
                raise ValueError(f"caractere inesperado na posição {pos}: {texto[pos:pos + 20]!r}")
            pos = m.end()
            tipo = m.lastgroup
            if tipo == "ws":
                continue
            self.toks.append((tipo, m.group(0), m.start(), m.end()))
        if pos != len(texto):
            raise ValueError(f"caractere inesperado na posição {pos}: {texto[pos:pos + 20]!r}")
        self.i = 0

    def peek(self, k=0):
        j = self.i + k
        return self.toks[j] if j < len(self.toks) else ("eof", "", len(self.t), len(self.t))

    def next(self):
        tok = self.peek()
        self.i += 1
        return tok

    def esperar(self, val):
        tok = self.next()
        if tok[1] != val:
            raise ValueError(f"esperava {val!r} na posição {tok[2]}, veio {tok[1]!r}")
        return tok

    def valor(self) -> Valor:
        tipo, v, a, _b = self.peek()
        if v == "{":
            return self.tabela()
        self.next()
        if tipo == "str":
            return _unescape(v[1:-1])
        if tipo == "num":
            if re.fullmatch(r"-?0x[0-9a-fA-F]+", v):
                return int(v, 16)
            return int(v) if re.fullmatch(r"-?\d+", v) else float(v)  # Lua aceita zeros à esquerda
        if tipo == "id":
            return Ident(v)
        raise ValueError(f"valor inesperado {v!r} na posição {a}")

    def tabela(self) -> Tabela:
        _, _, ini, _ = self.esperar("{")
        tab = Tabela(ini, -1)
        while True:
            tipo, v, _a, _b = self.peek()
            if v == "}":
                tab.fim = self.next()[3]
                return tab
            if tipo == "id" and self.peek(1)[1] == "=":
                self.next()
                self.next()
                tab.chaves[v] = self.valor()
                tab.ordem.append(("key", v))
            elif v == "[":
                self.next()
                k = self.valor()
                self.esperar("]")
                self.esperar("=")
                tab.chaves[k] = self.valor()
                tab.ordem.append(("key", k))
            else:
                tab.posicionais.append(self.valor())
                tab.ordem.append(("pos", len(tab.posicionais) - 1))
            if self.peek()[1] in (",", ";"):
                self.next()


def parse_script(texto: str) -> dict[str, Valor]:
    p = _Parser(texto)
    globais: dict[str, Valor] = {}
    while p.peek()[0] != "eof":
        tipo, nome, a, _ = p.next()
        if tipo != "id":
            raise ValueError(f"esperava nome global na posição {a}, veio {nome!r}")
        p.esperar("=")
        globais[nome] = p.valor()
    return globais
