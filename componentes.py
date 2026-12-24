"""Cartões de categoria, discos e painéis sobrepostos."""

from dataclasses import dataclass
import math

import flet as ft

from limpador import Categoria, Disco, Resultado, formatar_tamanho
from temas import AMOSTRAS, NOMES, Estilo

LARGURA_UTIL = 422
VAO = 7
LARGURA_CARTAO = (LARGURA_UTIL - VAO) / 2
ALTURA_CARTAO = 48
ALTURA_DISCO = 64


def suave(ms: int, curva=ft.AnimationCurve.EASE_OUT_CUBIC) -> ft.Animation:
    return ft.Animation(ms, curva)


@dataclass(frozen=True)
class Info:
    icone: ft.IconData
    curto: str
    ajuda: str
    cuidado: str = ""


INFO = {
    "temp_usuario": Info(
        ft.Icons.PERSON_OUTLINE,
        "Temp. do usuário",
        "Sobras que programas e instaladores deixam na pasta %TEMP%. "
        "Só apaga o que tem mais de 24 h.",
    ),
    "temp_sistema": Info(
        ft.Icons.DESKTOP_WINDOWS_OUTLINED,
        "Temp. do sistema",
        "Sobras do Windows na pasta C:\\Windows\\Temp, com mais de 24 h. "
        "Precisa de administrador.",
    ),
    "erros": Info(
        ft.Icons.WARNING_AMBER_ROUNDED,
        "Relatórios de erro",
        "Registros criados quando um programa trava. Só servem para investigar o erro.",
    ),
    "navegadores": Info(
        ft.Icons.LANGUAGE,
        "Navegadores",
        "Cópias de sites guardadas pelo Chrome, Edge, Brave e Firefox. "
        "Senhas, histórico e logins ficam. Feche o navegador antes.",
    ),
    "miniaturas": Info(
        ft.Icons.IMAGE_OUTLINED,
        "Miniaturas",
        "Prévias de fotos e vídeos nas pastas. O Windows cria de novo quando precisar.",
    ),
    "recentes": Info(
        ft.Icons.SCHEDULE,
        "Itens recentes",
        "Só os atalhos da lista de recentes. Seus arquivos e os itens fixados "
        "não são apagados.",
    ),
    "prefetch": Info(
        ft.Icons.SPEED,
        "Prefetch",
        "Dados que ajudam os programas a abrir mais rápido. Precisa de administrador.",
        "Libera pouco e pode deixar a próxima abertura mais lenta.",
    ),
    "lixeira": Info(
        ft.Icons.DELETE_OUTLINE,
        "Lixeira",
        "Tudo que está na Lixeira, em todos os discos.",
        "Não dá para recuperar depois.",
    ),
}


class Cartao(ft.Container):
    """Uma categoria. A cor se espalha a partir do ponto clicado."""

    ONDA = 2 * math.ceil(math.hypot(LARGURA_CARTAO, ALTURA_CARTAO))

    def __init__(
        self,
        indice: int,
        cat: Categoria,
        estilo: Estilo,
        bloqueado: bool,
        ao_clicar,
        ao_apontar,
    ):
        self.indice = indice
        self.cat = cat
        self.info = INFO[cat.id]
        self.estilo = estilo
        self.bloqueado = bloqueado
        self.marcado = cat.marcada and not bloqueado
        self.bytes = 0
        self.arquivos = 0

        self.onda = estilo.usar(
            ft.Container(
                width=self.ONDA,
                height=self.ONDA,
                border_radius=self.ONDA / 2,
                animate_scale=suave(650),
            ),
            bgcolor="ativo",
        )
        self._centrar_onda(LARGURA_CARTAO / 2, ALTURA_CARTAO / 2)
        self.andamento = estilo.usar(
            ft.Container(
                width=0,
                height=ALTURA_CARTAO,
                left=0,
                top=0,
                animate=suave(180),
            ),
            bgcolor="preencher",
        )
        self.icone = estilo.usar(
            ft.Icon(self.info.icone, size=20, animate_opacity=suave(400)),
            color=f"fatia{indice}",
        )
        self.tamanho = estilo.usar(ft.Text("…", size=11.5, no_wrap=True), color="apagado")
        self.disco = estilo.usar(
            ft.Container(
                width=20,
                height=20,
                border_radius=10,
                animate_scale=suave(500, ft.AnimationCurve.EASE_OUT_BACK),
                animate=suave(400),
            ),
            bgcolor="destaque",
        )
        self.visto = estilo.usar(
            ft.Icon(
                ft.Icons.CHECK_ROUNDED,
                size=15,
                animate_scale=suave(350, ft.AnimationCurve.EASE_OUT_BACK),
                animate_opacity=suave(250),
            ),
            color="fundo",
        )
        aro = estilo.usar(
            ft.Container(width=20, height=20, border_radius=10), borda="contorno"
        )
        super().__init__(
            content=ft.Stack(
                [
                    self.onda,
                    self.andamento,
                    ft.Container(
                        ft.Row(
                            [
                                self.icone,
                                ft.Column(
                                    [
                                        estilo.usar(
                                            ft.Text(
                                                self.info.curto, size=12.5, no_wrap=True
                                            ),
                                            color="texto",
                                        ),
                                        self.tamanho,
                                    ],
                                    spacing=0,
                                    expand=True,
                                    alignment=ft.MainAxisAlignment.CENTER,
                                ),
                                ft.Stack(
                                    [aro, self.disco, self.visto],
                                    width=20,
                                    height=20,
                                    alignment=ft.Alignment.CENTER,
                                    clip_behavior=ft.ClipBehavior.NONE,
                                ),
                            ],
                            spacing=10,
                        ),
                        width=LARGURA_CARTAO - 2,
                        height=ALTURA_CARTAO - 2,
                        padding=ft.Padding.symmetric(horizontal=12),
                    ),
                ],
                clip_behavior=ft.ClipBehavior.HARD_EDGE,
            ),
            width=LARGURA_CARTAO,
            height=ALTURA_CARTAO,
            border_radius=14,
            clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
            animate=suave(450),
            animate_opacity=suave(450),
            animate_offset=suave(500),
            opacity=0,
            offset=ft.Offset(0, 0.4),
            on_tap_down=None if bloqueado else self._tocou,
            on_click=None if bloqueado else lambda e: ao_clicar(self),
            on_hover=lambda e: ao_apontar(
                self.indice if str(e.data).lower() == "true" else -1
            ),
        )
        estilo.usar(self, bgcolor="cartao")
        self._pintar()

    def _centrar_onda(self, x: float, y: float):
        self.onda.left = x - self.ONDA
        self.onda.top = y - self.ONDA
        # A onda precisa cobrir o cartão mesmo quando nasce num canto.
        self.onda.width = self.onda.height = self.ONDA * 2
        self.onda.border_radius = self.ONDA

    def _tocou(self, e: ft.TapEvent):
        if e.local_position is not None:
            self._centrar_onda(e.local_position.x, e.local_position.y)
            self.onda.update()

    def marcar(self, valor: bool):
        if not self.bloqueado:
            self.marcado = valor
            self._pintar()

    def _pintar(self):
        m = self.marcado
        self.onda.scale = 1 if m else 0
        self.disco.scale = 1 if m else 0
        self.visto.scale = 1 if m else 0.3
        self.visto.opacity = 1 if m else 0
        self.icone.opacity = 1 if m else 0.6
        self.estilo.usar(self, borda="selecao" if m else "linha")

    def aparecer(self):
        self.opacity = 0.55 if self.bloqueado else 1
        self.offset = ft.Offset(0, 0)

    def medir(self, res: Resultado):
        self.bytes, self.arquivos = res.bytes, res.arquivos
        self.tamanho.value = (
            "Só administrador" if self.bloqueado else formatar_tamanho(res.bytes)
        )

    def preencher(self, fracao: float):
        self.andamento.width = LARGURA_CARTAO * fracao

    def concluir(self, feito: bool):
        self.preencher(0)
        self.estilo.usar(self.disco, bgcolor="ok" if feito else "destaque")


class CartaoDisco(ft.Container):
    def __init__(self, disco: Disco, largura: float, estilo: Estilo):
        self.disco_atual = disco
        self.estilo = estilo
        self.barra_util = largura - 26
        self.ganho = estilo.usar(
            ft.Text("", size=12, opacity=0, animate_opacity=suave(500)), color="ok"
        )
        self.linha = estilo.usar(ft.Text("", size=11.5, no_wrap=True), color="apagado")
        self.usado = estilo.usar(
            ft.Container(width=0, height=5, animate=suave(1100)), bgcolor="destaque"
        )
        self.livrado = estilo.usar(
            ft.Container(width=0, height=5, animate=suave(800)), bgcolor="ok"
        )
        super().__init__(
            content=ft.Column(
                [
                    ft.Row(
                        [
                            estilo.usar(
                                ft.Text(
                                    f"{disco.letra} {disco.nome}",
                                    size=12,
                                    weight=ft.FontWeight.W_600,
                                    no_wrap=True,
                                    overflow=ft.TextOverflow.ELLIPSIS,
                                    expand=True,
                                ),
                                color="texto",
                            ),
                            self.ganho,
                        ],
                        spacing=8,
                    ),
                    self.linha,
                    estilo.usar(
                        ft.Container(
                            ft.Row([self.usado, self.livrado], spacing=0),
                            width=self.barra_util,
                            height=5,
                            border_radius=3,
                            clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
                            margin=ft.Margin.only(top=5),
                        ),
                        bgcolor="trilho",
                    ),
                ],
                spacing=0,
            ),
            width=largura,
            height=ALTURA_DISCO,
            border_radius=14,
            padding=ft.Padding.only(left=12, right=12, top=7),
            animate=suave(600),
        )
        estilo.usar(self, bgcolor="cartao", borda="linha")

    def mostrar(self, disco: Disco, antes: Disco | None = None):
        """Com `antes`, mostra quanto o espaço ocupado diminuiu."""
        self.disco_atual = disco
        diferenca = antes.ocupado - disco.ocupado if antes else 0
        mudou = diferenca >= 1024 * 1024
        cabe = self.barra_util
        self.usado.width = cabe * disco.ocupado / disco.total
        # Num disco grande, 1 GB seria invisível: o trecho verde tem mínimo.
        self.livrado.width = (
            min(cabe - self.usado.width, max(4, cabe * diferenca / disco.total))
            if mudou
            else 0
        )
        self.ganho.opacity = 1 if mudou else 0
        if mudou:
            self.ganho.value = f"−{formatar_tamanho(diferenca)}"
            self.linha.value = (
                f"Ocupado: {formatar_tamanho(antes.ocupado)} → "
                f"{formatar_tamanho(disco.ocupado)}"
            )
        else:
            self.linha.value = (
                f"{formatar_tamanho(disco.livre)} livres de "
                f"{formatar_tamanho(disco.total)}"
            )
        self.estilo.usar(self, borda="ok" if mudou else "linha")
        return mudou


class Discos(ft.Column):
    """Dois discos por página; setas e roda do mouse passam as páginas."""

    def __init__(self, discos: list[Disco], estilo: Estilo):
        self.estilo = estilo
        self.pagina = 0
        largura = LARGURA_UTIL if len(discos) == 1 else LARGURA_CARTAO
        self.cartoes = [CartaoDisco(d, largura, estilo) for d in discos]
        self.paginas = max(1, math.ceil(len(discos) / 2))
        self.faixa = ft.Row(
            self.cartoes,
            spacing=VAO,
            width=max(LARGURA_UTIL, len(discos) * (largura + VAO)),
            left=0,
            top=0,
            animate_position=suave(450),
        )
        janela = ft.Stack(
            [self.faixa],
            width=LARGURA_UTIL,
            height=ALTURA_DISCO,
            clip_behavior=ft.ClipBehavior.HARD_EDGE,
        )
        controles: list[ft.Control] = [janela]
        if self.paginas > 1:
            controles = [ft.GestureDetector(janela, on_scroll=self._rolou)]
            self.voltar = self._seta(ft.Icons.CHEVRON_LEFT, "Discos anteriores", -1)
            self.avancar = self._seta(ft.Icons.CHEVRON_RIGHT, "Próximos discos", 1)
            self.pontos = [
                ft.Container(width=6, height=6, border_radius=3, animate=suave(300))
                for _ in range(self.paginas)
            ]
            controles.append(
                ft.Row(
                    [self.voltar, ft.Row(self.pontos, spacing=5), self.avancar],
                    spacing=6,
                    height=18,
                    alignment=ft.MainAxisAlignment.CENTER,
                )
            )
        super().__init__(controles, spacing=0, visible=bool(discos))
        self._pintar_pontos()

    @property
    def altura_extra(self) -> int:
        return 18 if self.paginas > 1 else 0

    def _seta(self, icone, dica: str, passo: int) -> ft.Container:
        return ft.Container(
            self.estilo.usar(ft.Icon(icone, size=17), color="apagado"),
            width=26,
            height=18,
            tooltip=dica,
            on_click=lambda e: self.ir(self.pagina + passo),
        )

    def _rolou(self, e: ft.ScrollEvent):
        if e.scroll_delta is not None and e.scroll_delta.y:
            self.ir(self.pagina + (1 if e.scroll_delta.y > 0 else -1))

    def _pintar_pontos(self):
        if self.paginas < 2:
            return
        for i, ponto in enumerate(self.pontos):
            atual = i == self.pagina
            ponto.width = 16 if atual else 6
            self.estilo.usar(ponto, bgcolor="destaque" if atual else "contorno")
        self.voltar.opacity = 0.35 if self.pagina == 0 else 1
        self.avancar.opacity = 0.35 if self.pagina == self.paginas - 1 else 1

    def ir(self, pagina: int):
        self.pagina = max(0, min(self.paginas - 1, pagina))
        primeiro = min(self.pagina * 2, max(0, len(self.cartoes) - 2))
        self.faixa.left = -primeiro * (LARGURA_CARTAO + VAO)
        self._pintar_pontos()
        self.update()

    def mostrar(self, discos: list[Disco], antes: list[Disco] | None = None):
        novos = {d.letra: d for d in discos}
        velhos = {d.letra: d for d in antes or []}
        mudados = []
        for i, cartao in enumerate(self.cartoes):
            letra = cartao.disco_atual.letra
            if letra in novos and cartao.mostrar(novos[letra], velhos.get(letra)):
                mudados.append(i)
        if mudados:
            self.ir(mudados[0] // 2)


class Painel(ft.Container):
    """Tela que sobe por cima da janela (ajuda e detalhes)."""

    def __init__(self, titulo: str, conteudo: ft.Control, estilo: Estilo):
        self.aberto = False
        super().__init__(
            content=ft.Column(
                [
                    ft.Row(
                        [
                            estilo.usar(
                                ft.Text(
                                    titulo,
                                    size=14,
                                    weight=ft.FontWeight.W_600,
                                    expand=True,
                                ),
                                color="texto",
                            ),
                            estilo.usar(
                                ft.IconButton(
                                    ft.Icons.CLOSE,
                                    icon_size=17,
                                    width=32,
                                    height=32,
                                    padding=0,
                                    tooltip="Voltar",
                                    on_click=lambda e: self.abrir(False),
                                ),
                                icon_color="apagado",
                            ),
                        ],
                        height=36,
                    ),
                    conteudo,
                ],
                spacing=6,
            ),
            left=0,
            top=0,
            right=0,
            bottom=0,
            border_radius=20,
            padding=ft.Padding.only(left=18, right=18, top=10, bottom=14),
            opacity=0,
            offset=ft.Offset(0, 0.04),
            animate_opacity=suave(300),
            animate_offset=suave(400),
            ignore_interactions=True,
        )
        estilo.usar(self, bgcolor="fundo")

    def abrir(self, valor: bool):
        self.aberto = valor
        self.opacity = 1 if valor else 0
        self.offset = ft.Offset(0, 0 if valor else 0.04)
        self.ignore_interactions = not valor
        self.update()


def lista_ajuda(categorias: list[Categoria], estilo: Estilo) -> ft.Control:
    itens = []
    for i, cat in enumerate(categorias):
        info = INFO[cat.id]
        textos = [
            estilo.usar(
                ft.Text(cat.nome, size=13, weight=ft.FontWeight.W_600), color="texto"
            ),
            estilo.usar(ft.Text(info.ajuda, size=11.5), color="apagado"),
        ]
        if info.cuidado:
            textos.append(estilo.usar(ft.Text(info.cuidado, size=11.5), color="aviso"))
        itens.append(
            estilo.usar(
                ft.Container(
                    ft.Row(
                        [
                            estilo.usar(
                                ft.Icon(info.icone, size=20), color=f"fatia{i}"
                            ),
                            ft.Column(textos, spacing=0, expand=True),
                        ],
                        spacing=12,
                        vertical_alignment=ft.CrossAxisAlignment.START,
                    ),
                    border_radius=14,
                    padding=ft.Padding.symmetric(horizontal=12, vertical=7),
                ),
                bgcolor="cartao",
                borda="linha",
            )
        )
    return ft.ListView(itens, spacing=6, expand=True)


class MenuTemas(ft.Container):
    def __init__(self, estilo: Estilo, ao_escolher):
        self.estilo = estilo
        self.aberto = False
        self.linhas: dict[str, tuple[ft.Container, ft.Icon]] = {}
        for tema, nome in NOMES.items():
            centro, borda = AMOSTRAS[tema]
            visto = estilo.usar(
                ft.Icon(
                    ft.Icons.CHECK_ROUNDED,
                    size=17,
                    animate_scale=suave(300, ft.AnimationCurve.EASE_OUT_BACK),
                    animate_opacity=suave(250),
                ),
                color="destaque",
            )
            linha = ft.Container(
                ft.Row(
                    [
                        ft.Container(
                            width=20,
                            height=20,
                            border_radius=10,
                            bgcolor=centro,
                            border=ft.Border.all(1.5, borda),
                        ),
                        estilo.usar(ft.Text(nome, size=13, expand=True), color="texto"),
                        visto,
                    ],
                    spacing=10,
                ),
                height=38,
                border_radius=9,
                padding=ft.Padding.symmetric(horizontal=10),
                animate=suave(250),
                on_click=lambda e, t=tema: ao_escolher(t),
            )
            self.linhas[tema] = (linha, visto)
        super().__init__(
            content=ft.Column([linha for linha, _ in self.linhas.values()], spacing=2),
            width=196,
            right=52,
            top=50,
            padding=6,
            border_radius=14,
            shadow=ft.BoxShadow(
                blur_radius=28,
                color=ft.Colors.with_opacity(0.45, "#000000"),
                offset=ft.Offset(0, 10),
            ),
            opacity=0,
            scale=0.92,
            animate_opacity=suave(220),
            animate_scale=suave(280),
            ignore_interactions=True,
        )
        estilo.usar(self, bgcolor="cartao", borda="borda")
        self.pintar()

    def pintar(self):
        for tema, (linha, visto) in self.linhas.items():
            atual = tema == self.estilo.tema
            self.estilo.usar(linha, bgcolor="ativo" if atual else "cartao")
            visto.scale = 1 if atual else 0.4
            visto.opacity = 1 if atual else 0

    def abrir(self, valor: bool):
        self.aberto = valor
        self.opacity = 1 if valor else 0
        self.scale = 1 if valor else 0.92
        self.ignore_interactions = not valor
        self.update()
