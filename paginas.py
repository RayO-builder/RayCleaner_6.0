"""Abas Otimizar e Histórico, busca de arquivos grandes e escolha de partes."""

import asyncio
import os
from pathlib import Path
import threading
import time

import flet as ft

import limpador
import otimizador
from componentes import BARRA, LARGURA_UTIL, Painel, confirmar, suave
from limpador import formatar_tamanho
from otimizador import DESLIGADA, MENSAL, SEMANAL, Inicio
from temas import Estilo


def _texto(estilo: Estilo, valor: str, tamanho=13, cor="texto", **kw) -> ft.Text:
    return estilo.usar(ft.Text(valor, size=tamanho, **kw), color=cor)


def _titulo(estilo: Estilo, valor: str, **kw) -> ft.Text:
    return _texto(estilo, valor, 14, weight=ft.FontWeight.W_600, **kw)


def _caixa(estilo: Estilo, conteudo: ft.Control, **kw) -> ft.Container:
    kw.setdefault("padding", ft.Padding.symmetric(horizontal=16, vertical=13))
    kw.setdefault("width", LARGURA_UTIL)
    return estilo.usar(
        ft.Container(conteudo, border_radius=14, **kw), bgcolor="cartao", borda="linha"
    )


CORES_CHAVE = {
    "active_color": "fundo",
    "active_track_color": "destaque",
    "inactive_thumb_color": "apagado",
    "inactive_track_color": "trilho",
}


class _Provisorio:
    """Usa o estilo em linhas recriadas, soltando as antigas da memória."""

    def __init__(self, estilo: Estilo):
        self.estilo = estilo
        self._controles: list[ft.Control] = []

    def usar(self, controle, **usos):
        self._controles.append(controle)
        return self.estilo.usar(controle, **usos)

    def limpar(self):
        for c in self._controles:
            self.estilo.esquecer(c)
        self._controles.clear()


class Escolhas(ft.Row):
    """Botões em linha em que só um fica aceso."""

    def __init__(self, opcoes: dict, estilo: Estilo, ao_escolher):
        self.estilo = estilo
        self.itens = {}
        for valor, nome in opcoes.items():
            texto = ft.Text(nome, size=12.5, no_wrap=True)
            caixa = ft.Container(
                texto,
                border_radius=9,
                padding=ft.Padding.symmetric(horizontal=12, vertical=6),
                animate=suave(250),
                on_click=lambda e, v=valor: self.page.run_task(ao_escolher, v),
            )
            self.itens[valor] = (caixa, texto)
        super().__init__([c for c, _ in self.itens.values()], spacing=6, wrap=True)
        self.acender(None)

    def acender(self, valor):
        for v, (caixa, texto) in self.itens.items():
            aceso = v == valor
            self.estilo.usar(caixa, bgcolor="destaque" if aceso else "ativo")
            self.estilo.usar(texto, color="fundo" if aceso else "texto")


class PaginaOtimizar(ft.Column):
    def __init__(self, estilo: Estilo, admin: bool, ao_procurar):
        self.estilo = estilo
        self.admin = admin
        self.provisorio = _Provisorio(estilo)
        self._agendando = False

        self.agenda = Escolhas(
            {DESLIGADA: "Desligada", SEMANAL: "Semanal", MENSAL: "Mensal"},
            estilo,
            self._agendar,
        )
        self.agenda_texto = _texto(estilo, "Verificando…", 12, "apagado")
        self.resumo = _texto(estilo, "", 12.5, "apagado")
        self.lista = ft.ListView(spacing=8, expand=True, padding=ft.Padding.only(right=BARRA))
        procurar = estilo.usar(
            ft.Container(
                _texto(estilo, "Procurar", 13, "fundo", weight=ft.FontWeight.W_600),
                border_radius=10,
                padding=ft.Padding.symmetric(horizontal=14, vertical=8),
                on_click=ao_procurar,
            ),
            bgcolor="destaque",
        )
        super().__init__(
            [
                _caixa(
                    estilo,
                    ft.Column(
                        [
                            _titulo(estilo, "Limpeza agendada"),
                            self.agenda_texto,
                            ft.Container(self.agenda, margin=ft.Margin.only(top=6)),
                        ],
                        spacing=2,
                    ),
                ),
                _caixa(
                    estilo,
                    ft.Row(
                        [
                            ft.Column(
                                [
                                    _titulo(estilo, "Arquivos grandes"),
                                    _texto(
                                        estilo,
                                        "Mostra o que ocupa mais espaço e deixa você apagar.",
                                        12,
                                        "apagado",
                                    ),
                                ],
                                spacing=2,
                                expand=True,
                            ),
                            procurar,
                        ]
                    ),
                ),
                ft.Row(
                    [_titulo(estilo, "Iniciam com o Windows", expand=True), self.resumo],
                    height=28,
                    width=LARGURA_UTIL,
                ),
                self.lista,
            ],
            spacing=12,
            expand=True,
        )

    async def abrir(self):
        itens, frequencia = await asyncio.gather(
            asyncio.to_thread(otimizador.listar_inicio),
            asyncio.to_thread(otimizador.ler_agenda),
        )
        self.itens = itens
        self.provisorio.limpar()
        self.lista.controls = [self._linha(i) for i in itens]
        self._resumir()
        self._mostrar_agenda(frequencia)
        self.update()

    def _resumir(self):
        ligados = sum(i.ligado for i in self.itens)
        self.resumo.value = f"{ligados} de {len(self.itens)} ligados"
        self.estilo.usar(self.resumo, color="apagado")

    def _linha(self, item: Inicio) -> ft.Control:
        usar = self.provisorio.usar
        preso = item.precisa_admin and not self.admin
        botao = ft.Switch(
            value=item.ligado,
            scale=0.75,
            disabled=preso,
            tooltip="Só administrador" if preso else "Abrir junto com o Windows",
            on_change=lambda e: self.page.run_task(self._mudar, item, e.control),
        )
        usar(
            botao,
            **CORES_CHAVE,
        )
        detalhe = "Só administrador" if preso else item.comando
        return usar(
            ft.Container(
                ft.Row(
                    [
                        ft.Column(
                            [
                                usar(ft.Text(item.nome, size=13, no_wrap=True), color="texto"),
                                usar(
                                    ft.Text(
                                        detalhe,
                                        size=11.5,
                                        max_lines=1,
                                        overflow=ft.TextOverflow.ELLIPSIS,
                                        tooltip=item.comando,
                                    ),
                                    color="apagado",
                                ),
                            ],
                            spacing=0,
                            expand=True,
                            alignment=ft.MainAxisAlignment.CENTER,
                        ),
                        botao,
                    ],
                    spacing=8,
                ),
                height=58,
                border_radius=14,
                padding=ft.Padding.only(left=14, right=4),
            ),
            bgcolor="cartao",
            borda="linha",
        )

    async def _mudar(self, item: Inicio, botao: ft.Switch):
        ligar = bool(botao.value)
        feito = await asyncio.to_thread(otimizador.mudar_inicio, item, ligar)
        self.itens = await asyncio.to_thread(otimizador.listar_inicio)
        self._resumir()
        if not feito:
            botao.value = not ligar
            self.resumo.value = "O Windows não deixou mudar"
            self.estilo.usar(self.resumo, color="aviso")
        self.update()

    def _mostrar_agenda(self, frequencia: str):
        self.agenda.acender(frequencia)
        self.agenda_texto.value = {
            DESLIGADA: "Apaga temporários e relatórios de erro sozinha.",
            SEMANAL: "Todo domingo ao meio-dia: temporários e relatórios de erro.",
            MENSAL: "Todo dia 1º ao meio-dia: temporários e relatórios de erro.",
        }[frequencia]
        self.estilo.usar(self.agenda_texto, color="apagado")

    async def _agendar(self, frequencia: str):
        if self._agendando:
            return
        self._agendando = True
        try:
            feito = await asyncio.to_thread(otimizador.agendar, frequencia)
            self._mostrar_agenda(await asyncio.to_thread(otimizador.ler_agenda))
        finally:
            self._agendando = False
        if not feito:
            self.agenda_texto.value = "O Windows não deixou mudar o agendamento."
            self.estilo.usar(self.agenda_texto, color="aviso")
        self.update()


class PaginaHistorico(ft.Column):
    def __init__(self, estilo: Estilo):
        self.provisorio = _Provisorio(estilo)
        self.total = _texto(estilo, "", 30, "destaque", weight=ft.FontWeight.BOLD)
        self.resumo = _texto(estilo, "", 13, "apagado")
        self.lista = ft.ListView(spacing=8, expand=True, padding=ft.Padding.only(right=BARRA))
        super().__init__(
            [
                _caixa(
                    estilo,
                    ft.Column([self.total, self.resumo], spacing=0),
                    padding=ft.Padding.symmetric(horizontal=16, vertical=14),
                ),
                self.lista,
            ],
            spacing=10,
            expand=True,
        )

    async def abrir(self):
        registros = await asyncio.to_thread(limpador.ler_registros)
        self.total.value = formatar_tamanho(limpador.total_historico())
        self.resumo.value = "liberados até hoje"
        self.provisorio.limpar()
        usar = self.provisorio.usar
        if not registros:
            self.lista.controls = [
                ft.Container(
                    usar(
                        ft.Text("As próximas limpezas aparecem aqui.", size=13),
                        color="apagado",
                    ),
                    padding=16,
                    alignment=ft.Alignment.CENTER,
                )
            ]
        else:
            self.lista.controls = [self._linha(r) for r in registros]
        self.update()

    def _linha(self, r: dict) -> ft.Control:
        usar = self.provisorio.usar
        quando = time.strftime("%d/%m/%Y às %H:%M", time.localtime(r["quando"]))
        tipo = "Agendada" if r.get("agendada") else "Manual"
        return usar(
            ft.Container(
                ft.Row(
                    [
                        ft.Column(
                            [
                                usar(ft.Text(quando, size=13), color="texto"),
                                usar(ft.Text(tipo, size=12), color="apagado"),
                            ],
                            spacing=0,
                            expand=True,
                        ),
                        usar(
                            ft.Text(
                                formatar_tamanho(r["bytes"]),
                                size=14,
                                weight=ft.FontWeight.W_600,
                            ),
                            color="ok",
                        ),
                    ]
                ),
                border_radius=14,
                padding=ft.Padding.symmetric(horizontal=14, vertical=8),
            ),
            bgcolor="cartao",
            borda="linha",
        )


class PainelGrandes(Painel):
    def __init__(self, estilo: Estilo):
        self.estilo = estilo
        self.provisorio = _Provisorio(estilo)
        self._apagando = False
        self.cancelar = threading.Event()
        lugares = {str(Path.home()): "Minha pasta"}
        lugares |= {f"{d.letra}\\": f"Disco {d.letra}" for d in limpador.listar_discos()}
        self.lugares = Escolhas(lugares, estilo, self._procurar)
        self.situacao = _texto(estilo, "Escolha onde procurar.", 12.5, "apagado")
        self.lista = ft.ListView(spacing=8, expand=True, padding=ft.Padding.only(right=BARRA))
        super().__init__(
            "Arquivos grandes",
            ft.Column([self.lugares, self.situacao, self.lista], spacing=10, expand=True),
            estilo,
            ao_fechar=self.cancelar.set,
        )

    async def _procurar(self, lugar: str):
        # Cada busca tem o seu sinal: a anterior para sem afetar a nova.
        self.cancelar.set()
        parar = self.cancelar = threading.Event()
        self.ao_fechar = parar.set
        vistos = [0]
        self.estilo.usar(self.situacao, color="apagado")
        self.lugares.acender(lugar)
        self.provisorio.limpar()
        self.lista.controls = []
        tarefa = asyncio.create_task(
            asyncio.to_thread(
                otimizador.procurar_grandes,
                Path(lugar),
                parar,
                lambda n: vistos.__setitem__(0, n),
            )
        )
        while not tarefa.done():
            if not parar.is_set():
                numero = f"{vistos[0]:,}".replace(",", ".")
                self.situacao.value = f"Procurando… {numero} arquivos vistos"
                self.update()
            await asyncio.wait({tarefa}, timeout=0.25)
        if parar is not self.cancelar:
            return  # outra busca tomou o lugar
        if parar.is_set():
            self.situacao.value = "Busca interrompida."
            self.lugares.acender(None)
        else:
            achados = tarefa.result()
            soma = formatar_tamanho(sum(t for t, _ in achados))
            self.situacao.value = (
                f"{len(achados)} maiores, com mais de 100 MB: {soma}"
                if achados
                else "Nenhum arquivo com mais de 100 MB."
            )
            self.lista.controls = [self._linha(t, c) for t, c in achados]
        self.update()

    def _menu_apagar(self, caminho: str) -> ft.Control:
        usar = self.provisorio.usar
        pasta = str(Path(caminho).parent)

        def opcao(icone, nome: str, alvo: str) -> ft.PopupMenuItem:
            motivo = otimizador.motivo_protegido(alvo)
            normal = ft.FontWeight.NORMAL
            textos = [
                usar(
                    ft.Text(nome, size=13, weight=normal),
                    color="apagado" if motivo else "texto",
                )
            ]
            if motivo:
                aviso = ft.Text(motivo, size=11.5, weight=normal)
                textos.append(usar(aviso, color="apagado"))
            return ft.PopupMenuItem(
                content=ft.Row(
                    [
                        usar(
                            ft.Icon(icone, size=18),
                            color="apagado" if motivo else "aviso",
                        ),
                        ft.Column(textos, spacing=0, tight=True),
                    ],
                    spacing=10,
                    tight=True,
                ),
                disabled=bool(motivo),
                on_click=lambda e: self.page.run_task(self._perguntar, alvo),
            )

        return usar(
            ft.PopupMenuButton(
                icon=ft.Icons.DELETE_OUTLINE,
                icon_size=18,
                width=34,
                height=34,
                padding=0,
                tooltip="Apagar",
                shape=ft.RoundedRectangleBorder(radius=12),
                items=[
                    opcao(ft.Icons.INSERT_DRIVE_FILE_OUTLINED, "Apagar o arquivo", caminho),
                    opcao(ft.Icons.FOLDER_OUTLINED, "Apagar a pasta inteira", pasta),
                ],
            ),
            icon_color="aviso",
            bgcolor="ativo",
        )

    def _avisar(self, mensagem: str, cor: str = "apagado"):
        self.situacao.value = mensagem
        self.estilo.usar(self.situacao, color=cor)
        self.update()

    async def _perguntar(self, alvo: str):
        """Mostra exatamente o que vai sair antes de mexer em qualquer coisa."""
        if self._apagando:
            return
        # Sinal novo: o da busca fica acionado se o painel já foi fechado.
        parar = self.cancelar = threading.Event()
        self.ao_fechar = parar.set
        if os.path.isdir(alvo):
            self._avisar("Calculando o tamanho da pasta…")
            tamanho, quantos = await asyncio.to_thread(
                otimizador.medir_pasta, alvo, parar
            )
            if parar.is_set():
                return  # o painel foi fechado ou começou outra busca
            self._avisar("Confirme se quer apagar.")
            titulo = "Apagar a pasta inteira?"
            arquivos = "1 arquivo" if quantos == 1 else f"{quantos} arquivos"
            oque = f"Tudo que está nela sai junto: {arquivos}, {formatar_tamanho(tamanho)}."
        elif os.path.exists(alvo):
            titulo = "Apagar este arquivo?"
            oque = f"Tamanho: {formatar_tamanho(os.path.getsize(alvo))}."
        else:
            self._avisar("Esse item não existe mais.", "aviso")
            return

        async def apagar():
            await self._apagar(alvo)

        confirmar(
            self.page,
            self.estilo,
            titulo,
            f"{alvo}\n\n{oque}\n\nVai para a Lixeira; o espaço só é liberado quando "
            "você a esvaziar. Se for de um jogo ou programa, prefira desinstalar.",
            "Sim, apagar",
            apagar,
        )

    async def _apagar(self, alvo: str):
        self._apagando = True
        self._avisar("Movendo para a Lixeira…")
        try:
            feito = await asyncio.to_thread(otimizador.mandar_para_lixeira, alvo)
        finally:
            self._apagando = False
        # Apagar uma pasta pode tirar vários itens da lista.
        self.lista.controls = [
            c for c in self.lista.controls if os.path.exists(c.data)
        ]
        if feito:
            self._avisar(f"“{Path(alvo).name}” foi para a Lixeira.", "ok")
        else:
            self._avisar("Não deu para apagar. Pode estar em uso ou protegido.", "aviso")

    def _linha(self, tamanho: int, caminho: str) -> ft.Control:
        usar = self.provisorio.usar
        p = Path(caminho)

        def texto(valor, tam, cor):
            return usar(
                ft.Text(valor, size=tam, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                color=cor,
            )

        return usar(
            ft.Container(
                ft.Row(
                    [
                        ft.Column(
                            [texto(p.name, 13, "texto"), texto(str(p.parent), 11.5, "apagado")],
                            spacing=0,
                            expand=True,
                        ),
                        usar(
                            ft.Text(
                                formatar_tamanho(tamanho),
                                size=13,
                                weight=ft.FontWeight.W_600,
                            ),
                            color="texto",
                        ),
                        usar(
                            ft.IconButton(
                                ft.Icons.FOLDER_OPEN,
                                icon_size=18,
                                width=34,
                                height=34,
                                padding=0,
                                tooltip="Mostrar na pasta",
                                on_click=lambda e: self._mostrar(caminho),
                            ),
                            icon_color="apagado",
                        ),
                        self._menu_apagar(caminho),
                    ],
                    spacing=6,
                ),
                border_radius=14,
                data=caminho,
                tooltip=caminho,
                padding=ft.Padding.only(left=14, right=6, top=9, bottom=9),
            ),
            bgcolor="cartao",
            borda="linha",
        )

    def _mostrar(self, caminho: str):
        if not otimizador.mostrar_na_pasta(caminho):
            self.situacao.value = "Esse arquivo não existe mais."
            self.situacao.update()


class PainelPartes(Painel):
    """Escolhe o que entra numa categoria, como só um dos navegadores."""

    def __init__(self, estilo: Estilo, admin: bool, ao_fechar):
        self.admin = admin
        self.provisorio = _Provisorio(estilo)
        self.lista = ft.ListView(spacing=8, expand=True)
        super().__init__(
            "O que limpar", self.lista, estilo, ao_fechar=lambda: ao_fechar(self.cartao)
        )

    def escolher(self, cartao):
        self.cartao = cartao
        self.titulo.value = cartao.cat.nome
        self.provisorio.limpar()
        self.lista.controls = [
            self._linha(p) for p in limpador.partes_instaladas(cartao.cat)
        ]
        self.abrir(True)

    def _linha(self, parte) -> ft.Control:
        usar = self.provisorio.usar
        preso = parte.precisa_admin and not self.admin

        def mudou(e):
            fora = self.cartao.fora
            ligado = bool(e.control.value)
            self.cartao.fora = fora - {parte.id} if ligado else fora | {parte.id}

        botao = usar(
            ft.Switch(
                value=parte.id not in self.cartao.fora and not preso,
                scale=0.75,
                disabled=preso,
                on_change=mudou,
            ),
            **CORES_CHAVE,
        )
        textos = [usar(ft.Text(parte.nome, size=14), color="texto")]
        if preso:
            textos.append(usar(ft.Text("Só administrador", size=12), color="apagado"))
        return usar(
            ft.Container(
                ft.Row(
                    [
                        ft.Column(
                            textos,
                            spacing=0,
                            expand=True,
                            alignment=ft.MainAxisAlignment.CENTER,
                        ),
                        botao,
                    ]
                ),
                height=60,
                border_radius=14,
                padding=ft.Padding.only(left=14, right=4),
            ),
            bgcolor="cartao",
            borda="linha",
        )
