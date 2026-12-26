"""Paletas do RayCleaner e troca de tema em tempo real."""

import flet as ft

_CHAVES = (
    "fundo cartao ativo linha borda contorno selecao trilho preencher "
    "apagado texto destaque ok aviso"
).split()

# Uma cor por categoria, na ordem de limpador.CATEGORIAS. Vizinhas no círculo
# foram validadas para daltonismo; mudar a ordem exige validar de novo.
_FATIAS_ESCURO = (
    "#338ced #e76624 #00a888 #9d33cf #0aac23 "
    "#e24d8b #d28e05 #d63a4a #9887ef #915018".split()
)
_FATIAS_CLARO = (
    "#257de0 #f47230 #00b894 #a9177e #008a17 "
    "#ee7fac #f2a600 #ec4647 #6a4ce2 #824200".split()
)


def _paleta(cores: str, fatias: list[str]) -> dict[str, str]:
    paleta = dict(zip(_CHAVES, cores.split(), strict=True))
    return paleta | {f"fatia{i}": cor for i, cor in enumerate(fatias)}


NOMES = {
    "preto": "Preto",
    "branco": "Branco",
    "azul": "Azul escuro",
    "vermelho": "Vermelho escuro",
    "roxo": "Roxo escuro",
}
# (centro, borda) da bolinha de cada tema no menu
AMOSTRAS = {
    "preto": ("#0a0b0c", "#f3f5f6"),
    "branco": ("#ffffff", "#98a2ae"),
    "azul": ("#10264d", "#a9c8ff"),
    "vermelho": ("#4d151b", "#ffb4b1"),
    "roxo": ("#37206a", "#d2b8ff"),
}
PALETAS = {
    "preto": _paleta(
        "#0a0b0c #101214 #1f2327 #1f2326 #34383c #4a5157 #59616a #1e2124 #2c3237 "
        "#9aa1a7 #f3f5f6 #f3f5f6 #6fe0b7 #ffd977",
        _FATIAS_ESCURO,
    ),
    "branco": _paleta(
        "#f6f7f9 #ffffff #e6eaef #dfe3e8 #c9d0d8 #98a2ae #7b8693 #dfe3e8 #cfd6de "
        "#566069 #14181d #1b2026 #0b7a53 #855600",
        _FATIAS_CLARO,
    ),
    "azul": _paleta(
        "#080f1f #0d172c #172643 #1a2a48 #2b3f66 #3f5785 #5573ab #17253f #25395f "
        "#98a9c9 #eef3ff #a9c8ff #6fe0b7 #ffd977",
        _FATIAS_ESCURO,
    ),
    "vermelho": _paleta(
        "#17080a #210d10 #37171b #3a1a1f #5a2a30 #7d4047 #a0565f #30141a #4e2228 "
        "#cda5a9 #fff1f1 #ffb4b1 #7be3b4 #ffd977",
        _FATIAS_ESCURO,
    ),
    "roxo": _paleta(
        "#110a1f #1a102d #2b1c49 #2e2049 #46336d #5f4a8c #7d66b3 #251840 #3c2963 "
        "#b0a2cc #f6f0ff #d2b8ff #74e3bd #ffd977",
        _FATIAS_ESCURO,
    ),
}


def misturar(a: str, b: str, t: float) -> str:
    """Cor entre `a` e `b` (#rrggbb), com t de 0 a 1."""
    return "#" + "".join(
        f"{round(int(a[i:i+2], 16) * (1 - t) + int(b[i:i+2], 16) * t):02x}"
        for i in (1, 3, 5)
    )


class Estilo:
    """Lembra qual cor do tema cada controle usa e repinta todos na troca."""

    def __init__(self, tema: str):
        self.tema = tema if tema in PALETAS else "preto"
        self._usos: dict[int, tuple[ft.Control, dict[str, str]]] = {}

    @property
    def cores(self) -> dict[str, str]:
        return PALETAS[self.tema]

    def usar(self, controle, **usos: str):
        """usar(c, color="texto", borda="linha"); chamar de novo substitui."""
        _, atuais = self._usos.setdefault(id(controle), (controle, {}))
        atuais.update(usos)
        self._aplicar(controle, usos)
        return controle

    def esquecer(self, controle):
        self._usos.pop(id(controle), None)

    def trocar(self, tema: str):
        self.tema = tema
        for controle, usos in self._usos.values():
            self._aplicar(controle, usos)

    def _aplicar(self, controle, usos: dict[str, str]):
        for atributo, chave in usos.items():
            cor = self.cores[chave]
            if atributo == "borda":
                controle.border = ft.Border.all(1, cor)
            else:
                setattr(controle, atributo, cor)
