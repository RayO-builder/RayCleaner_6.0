"""Janela principal do RayCleaner 6.0."""

import asyncio
import os
from pathlib import Path
import sys
import threading
import time

import flet as ft

import limpador
import otimizador
from componentes import (
    BARRA,
    Abas,
    LARGURA_UTIL,
    VAO,
    Cartao,
    Discos,
    MenuTemas,
    Painel,
    confirmar,
    lista_ajuda,
    suave,
)
from limpador import Resultado, formatar_tamanho
from medidor import ANALISANDO, FEITO, LIMPANDO, PRONTO, Medidor, dividir
from paginas import PaginaHistorico, PaginaOtimizar, PainelGrandes, PainelPartes
from temas import Estilo

LARGURA_JANELA, ALTURA_JANELA = 522, 810
ANALISE_MINIMA = 1.0  # segundos, para a lupa não piscar na tela
CATEGORIA_MINIMA = 0.35


class App:
    def __init__(self, page: ft.Page):
        self.page = page
        self.admin = limpador.is_admin()
        self.estilo = Estilo(limpador.ler_tema())
        self.ocupado = False
        self.conferindo = False  # medindo de novo depois da limpeza
        self.aba = 0
        self.cancelar = threading.Event()
        self._saida: asyncio.Task | None = None

        self._configurar_janela()
        self._montar()

    # ---------------------------------------------------------------- tela

    def _configurar_janela(self):
        base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
        self.logo = str(base / "logo.png")
        p = self.page
        p.title = "RayCleaner 6.0"
        p.padding = 0
        p.bgcolor = ft.Colors.TRANSPARENT
        p.window.bgcolor = ft.Colors.TRANSPARENT
        p.window.icon = str(base / "icone.ico")
        p.window.frameless = True
        p.window.resizable = False
        p.window.width = LARGURA_JANELA
        # Em telas baixas a janela encolhe e a lista de cartões rola mais.
        p.window.height = min(ALTURA_JANELA, limpador.altura_livre() - 12)
        p.window.on_event = self._evento_janela
        p.on_keyboard_event = self._tecla
        self._modo_claro()

    def _modo_claro(self):
        claro = self.estilo.tema == "branco"
        self.page.theme_mode = ft.ThemeMode.LIGHT if claro else ft.ThemeMode.DARK

    def _montar(self):
        usar = self.estilo.usar
        categorias = limpador.CATEGORIAS
        fora = limpador.ler_partes_fora()
        self.cartoes = [
            Cartao(
                i,
                cat,
                self.estilo,
                cat.precisa_admin and not self.admin,
                self._clicou,
                self._apontou_cartao,
                self._escolher_partes,
                fora.get(cat.id, frozenset()),
            )
            for i, cat in enumerate(categorias)
        ]
        self.medidor = Medidor(self.estilo, self.logo, len(categorias), self._apontou)
        self.discos = Discos(limpador.listar_discos(), self.estilo)

        self.contagem = usar(ft.Text("", size=12, expand=True), color="apagado")
        self.link_todos = usar(ft.Text("Marcar todos", size=12), color="texto")
        self.botao_texto = usar(
            ft.Text("Analisando…", size=14, weight=ft.FontWeight.BOLD), color="fundo"
        )
        self.botao = usar(
            ft.Container(
                self.botao_texto,
                width=LARGURA_UTIL,
                height=48,
                border_radius=14,
                alignment=ft.Alignment.CENTER,
                animate=suave(300),
                animate_scale=suave(150),
                on_click=self._botao_principal,
                on_tap_down=lambda e: self._apertar(True),
                on_hover=lambda e: self._apertar(False),
            ),
            bgcolor="destaque",
        )
        self.situacao = ft.Text(
            "", size=12, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS
        )
        usar(self.situacao, color="apagado")

        self.log = ft.ListView(spacing=5, expand=True, auto_scroll=True)
        self.ajuda = Painel(
            "O que cada opção limpa",
            lista_ajuda(categorias, self.estilo),
            self.estilo,
        )
        self.detalhes = Painel("Detalhes da limpeza", self.log, self.estilo)
        self.menu = MenuTemas(self.estilo, self._escolher_tema)
        self.fora_do_menu = ft.Container(
            left=0,
            top=0,
            right=0,
            bottom=0,
            visible=False,
            on_click=lambda e: self._abrir_menu(False),
        )

        self.otimizar = PaginaOtimizar(self.estilo, self.admin, self._abrir_grandes)
        self.historico = PaginaHistorico(self.estilo)
        self.grandes = PainelGrandes(self.estilo)
        self.partes = PainelPartes(self.estilo, self.admin, self._escolheu_partes)
        self.abas = Abas(
            ["Limpeza", "Otimizar", "Histórico"], self.estilo, self._trocar_aba
        )
        limpeza = ft.Column(
            [
                self.medidor,
                self.discos,
                ft.Row(
                    [
                        self.contagem,
                        self._link(
                            usar(ft.Text("Detalhes", size=12), color="apagado"),
                            lambda e: self.detalhes.abrir(True),
                        ),
                        self._link(self.link_todos, self._alternar_todos),
                    ],
                    height=36,
                    width=LARGURA_UTIL,
                    spacing=14,
                ),
                self._grupos(),
                ft.Container(height=12),
                self.botao,
                ft.Container(
                    self.situacao,
                    alignment=ft.Alignment.CENTER,
                    width=LARGURA_UTIL,
                    height=18,
                    margin=ft.Margin.only(top=6),
                ),
            ],
            spacing=0,
            expand=True,
        )
        self.telas = [
            ft.Container(
                tela,
                left=0,
                top=0,
                bottom=0,
                width=LARGURA_UTIL + BARRA,
                animate_opacity=suave(220),
            )
            for tela in (limpeza, self.otimizar, self.historico)
        ]
        self._mostrar_tela()
        principal = ft.Container(
            ft.Column(
                [
                    self._cabecalho(),
                    ft.Container(height=4),
                    self.abas,
                    ft.Container(height=12),
                    ft.Stack(self.telas, expand=True),
                ],
                spacing=0,
            ),
            left=0,
            top=0,
            right=0,
            bottom=0,
            padding=ft.Padding.only(left=18, right=4, top=8, bottom=8),
        )
        self.page.add(
            usar(
                ft.Container(
                    ft.Stack(
                        [
                            principal,
                            self.fora_do_menu,
                            self.menu,
                            self.ajuda,
                            self.detalhes,
                            self.grandes,
                            self.partes,
                        ],
                        expand=True,
                    ),
                    border_radius=20,
                    expand=True,
                    animate=suave(500),
                    clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
                ),
                bgcolor="fundo",
                borda="borda",
            )
        )

    def _grupos(self) -> ft.Control:
        """Cartões por grupo; a lista rola quando não cabe na janela."""
        grupos: dict[str, list[Cartao]] = {}
        for c in self.cartoes:
            grupos.setdefault(c.cat.grupo, []).append(c)
        linhas: list[ft.Control] = []
        for nome, cartoes in grupos.items():
            titulo = ft.Text(nome, size=12.5, weight=ft.FontWeight.W_600)
            linhas.append(
                ft.Container(
                    self.estilo.usar(titulo, color="apagado"),
                    padding=ft.Padding.only(top=12 if linhas else 0, bottom=7),
                )
            )
            linhas.append(
                ft.Row(
                    cartoes,
                    wrap=True,
                    spacing=VAO,
                    run_spacing=VAO,
                    width=LARGURA_UTIL + 1,
                )
            )
        return ft.Container(
            ft.Column(linhas, spacing=0, expand=True, scroll=ft.ScrollMode.AUTO),
            width=LARGURA_UTIL + BARRA,
            expand=True,
        )

    def _cabecalho(self) -> ft.Control:
        usar = self.estilo.usar

        def botao(icone, dica: str, acao) -> ft.IconButton:
            return usar(
                ft.IconButton(
                    icone,
                    icon_size=18,
                    width=32,
                    height=32,
                    padding=0,
                    tooltip=dica,
                    on_click=acao,
                ),
                icon_color="apagado",
            )

        itens: list[ft.Control] = [
            ft.WindowDragArea(
                ft.Container(
                    usar(
                        ft.Text("RayCleaner 6.0", size=14, weight=ft.FontWeight.W_600),
                        color="texto",
                    ),
                    height=36,
                    alignment=ft.Alignment.CENTER_LEFT,
                ),
                maximizable=False,
                expand=True,
            )
        ]
        if not self.admin:
            itens.append(
                self._link(
                    usar(ft.Text("Virar administrador", size=12), color="aviso"),
                    self._reabrir_admin,
                )
            )
        itens += [
            botao(
                ft.Icons.HELP_OUTLINE,
                "O que cada opção limpa",
                lambda e: self.ajuda.abrir(True),
            ),
            botao(
                ft.Icons.PALETTE_OUTLINED,
                "Temas",
                lambda e: self._abrir_menu(not self.menu.aberto),
            ),
            botao(ft.Icons.REMOVE, "Minimizar", self._minimizar),
            botao(ft.Icons.CLOSE, "Fechar", self._fechar),
        ]
        return ft.Row(itens, spacing=2, height=36, width=LARGURA_UTIL + 2)

    def _link(self, texto: ft.Text, acao) -> ft.Container:
        return ft.Container(
            texto,
            on_click=acao,
            border_radius=6,
            padding=ft.Padding.symmetric(horizontal=4, vertical=4),
        )

    # ---------------------------------------------------------------- abas

    def _mostrar_tela(self):
        for i, tela in enumerate(self.telas):
            tela.opacity = 1 if i == self.aba else 0
            tela.ignore_interactions = i != self.aba

    async def _trocar_aba(self, indice: int):
        self.aba = indice
        self.abas.acender(indice)
        self._mostrar_tela()
        self.page.update()
        if indice:
            await (self.otimizar if indice == 1 else self.historico).abrir()

    def _abrir_grandes(self, e):
        self.grandes.abrir(True)

    def _escolher_partes(self, cartao: Cartao):
        if not self.ocupado:
            self._partes_antes = cartao.fora
            self.partes.escolher(cartao)

    def _escolheu_partes(self, cartao: Cartao):
        if cartao.fora != self._partes_antes:
            self.page.run_task(self._medir_de_novo, cartao)

    async def _medir_de_novo(self, cartao: Cartao):
        if self.ocupado:
            return
        self.ocupado = True
        try:
            limpador.salvar_partes_fora({c.cat.id: c.fora for c in self.cartoes})
            await self._medir(cartao)
        finally:
            self.ocupado = False
        self._voltar_ao_pronto()
        self.page.update()

    # -------------------------------------------------------------- começo

    async def iniciar(self):
        await self.page.window.center()
        self.page.run_task(self.medidor.animar)
        self.page.run_task(self._entrada)
        await self.analisar()

    async def _entrada(self):
        for cartao in self.cartoes:
            cartao.aparecer()
            cartao.update()
            await asyncio.sleep(0.06)

    async def analisar(self):
        self.ocupado = True
        self.medidor.mudar(ANALISANDO)
        self.discos.mostrar([c.disco_atual for c in self.discos.cartoes])
        self._contar()
        self.page.update()
        await asyncio.gather(self._medir_todos(), asyncio.sleep(ANALISE_MINIMA))
        self.ocupado = False
        self._anotar("Análise concluída.")
        self._voltar_ao_pronto()
        total = limpador.total_historico()
        if total:
            self._dizer(f"Você já liberou {formatar_tamanho(total)} com o RayCleaner.")
        self.page.update()

    async def _medir_todos(self):
        for c in self.cartoes:
            await self._medir(c)

    async def _medir(self, c: Cartao):
        try:
            res = await asyncio.to_thread(
                limpador.analisar, c.cat, self.cancelar, c.fora
            )
        except Exception as exc:
            self._anotar(f"{c.cat.nome}: falha ao analisar ({exc})", "aviso")
            return
        c.medir(res)
        c.update()
        for aviso in res.avisos:
            self._anotar(f"{c.cat.nome}: {aviso}", "aviso")
        for nota in res.notas:
            self._anotar(f"{c.cat.nome}: {nota}")

    # -------------------------------------------------------------- seleção

    def _marcados(self) -> list[Cartao]:
        return [c for c in self.cartoes if c.marcado]

    def _pesos(self) -> list[int]:
        return [0 if c.bloqueado else c.bytes for c in self.cartoes]

    def _contar(self):
        n = len(self._marcados())
        self.contagem.value = f"{n} item marcado" if n == 1 else f"{n} itens marcados"
        livres = [c for c in self.cartoes if not c.bloqueado]
        self.link_todos.value = (
            "Desmarcar todos" if all(c.marcado for c in livres) else "Marcar todos"
        )

    def _mostrar_selecao(self):
        self._contar()
        partes = dividir(self._pesos())
        self.medidor.mostrar(
            [p if c.marcado else 0.0 for p, c in zip(partes, self.cartoes)],
            sum(c.bytes for c in self._marcados()),
        )

    def _voltar_ao_pronto(self):
        if self.medidor.modo == FEITO:
            self.discos.mostrar([c.disco_atual for c in self.discos.cartoes])
        for c in self.cartoes:
            c.concluir(False)
        self.medidor.mudar(PRONTO)
        self.medidor.legenda.value = "para liberar"
        self._estado_botao("Limpar agora")
        self._dizer("")
        self._mostrar_selecao()

    def _clicou(self, cartao: Cartao):
        cartao.scale = 1
        if self.ocupado:
            return
        cartao.marcar(not cartao.marcado)
        self._voltar_ao_pronto()
        self._destacar(cartao.indice)
        self.page.update()

    async def _alternar_todos(self, e):
        if self.ocupado:
            return
        livres = [c for c in self.cartoes if not c.bloqueado]
        valor = not all(c.marcado for c in livres)
        self._voltar_ao_pronto()
        for c in livres:
            if self.ocupado:
                return
            if c.marcado != valor:
                c.marcar(valor)
                self._mostrar_selecao()
                self.page.update()
                await asyncio.sleep(0.045)

    def _apontou_cartao(self, indice: int, entrou: bool):
        self.cartoes[indice].apontar(entrou and not self.cartoes[indice].bloqueado)
        self.cartoes[indice].update()
        self._apontou(indice if entrou else -1)

    def _apontou(self, indice: int):
        """Destaca a fatia. A saída espera um instante: ao passar de um cartão
        para outro o mouse fica fora dos dois, e o círculo piscaria."""
        if self._saida is not None:
            self._saida.cancel()
            self._saida = None
        if indice >= 0:
            if self.medidor.apontada != indice:
                self._destacar(indice)
                self._atualizar_textos()
        elif self.medidor.apontada >= 0:
            self._saida = self.page.run_task(self._sair)

    async def _sair(self):
        await asyncio.sleep(0.16)
        self._destacar(-1)
        self._atualizar_textos()

    def _atualizar_textos(self):
        self.medidor.legenda.update()
        self.situacao.update()

    def _destacar(self, indice: int):
        if self.medidor.modo != PRONTO:
            self.medidor.apontar(-1)
            return
        self.medidor.apontar(indice)
        if indice < 0:
            self.medidor.legenda.value = "para liberar"
            self._dizer("")
            return
        c = self.cartoes[indice]
        total = sum(self._pesos())
        if c.bloqueado:
            self._dizer("Precisa abrir como administrador")
            return
        self._dizer(c.cat.descricao)
        parte = 100 * c.bytes / total if total else 0
        texto = "menos de 1%" if 0 < parte < 1 else f"{parte:.0f}%"
        self.medidor.legenda.value = f"{c.info.curto}: {texto}"

    # -------------------------------------------------------------- limpeza

    async def _botao_principal(self, e):
        self.botao.scale = 1
        if self.conferindo:
            return
        if self.medidor.modo == LIMPANDO:
            self.cancelar.set()
            self.botao_texto.value = "Cancelando…"
        elif self.ocupado:
            return
        elif self.medidor.modo == FEITO:
            self._voltar_ao_pronto()
        elif not self._marcados():
            self._dizer("Escolha pelo menos um item.", "aviso")
        elif any(c.cat.id == "lixeira" and c.arquivos for c in self._marcados()):
            self._confirmar_lixeira()
        else:
            await self.limpar()
        self.page.update()

    def _confirmar_lixeira(self):
        lixeira = next(c for c in self.cartoes if c.cat.id == "lixeira")
        confirmar(
            self.page,
            self.estilo,
            "Esvaziar a Lixeira?",
            f"{lixeira.arquivos} item(ns), {formatar_tamanho(lixeira.bytes)}. "
            "Não dá para recuperar depois.",
            "Limpar tudo que marquei",
            self.limpar,
        )

    async def limpar(self):
        if self.ocupado:
            return
        self.ocupado = True
        self.cancelar.clear()
        marcados = self._marcados()
        antes = await asyncio.to_thread(limpador.listar_discos)
        # Categoria vazia também ganha uma fatia, para o círculo fechar.
        pesos = dividir([max(1, c.bytes) if c.marcado else 0 for c in self.cartoes])
        alvo = [0.0] * len(self.cartoes)

        self.medidor.apontar(-1)
        self.medidor.mudar(LIMPANDO)
        self.medidor.mostrar(list(alvo), 0)
        self.medidor.legenda.value = "liberados"
        self._estado_botao("Cancelar", discreto=True)
        self._anotar("Limpeza iniciada.")
        self.page.update()
        await asyncio.sleep(0.5)

        liberado = ignorados = 0
        com_aviso = False
        for cartao in marcados:
            if self.cancelar.is_set():
                break
            self._dizer(f"Limpando {cartao.cat.nome.lower()}…")
            self.situacao.update()
            res, falha = await self._limpar_um(cartao, pesos, alvo, liberado)
            liberado += res.bytes
            ignorados += res.ignorados
            com_aviso |= self._relatar(cartao, res, falha)

        cancelado = self.cancelar.is_set()
        self.cancelar.clear()
        # Cancelar aqui interromperia só a medição e deixaria tamanhos errados.
        self.conferindo = True
        self._estado_botao("Conferindo…", discreto=True)
        self.page.update()
        try:
            total = await asyncio.to_thread(limpador.somar_historico, liberado)
            await self._medir_todos()
            depois = await asyncio.to_thread(limpador.listar_discos)
        finally:
            self.conferindo = False
            self.ocupado = False

        if cancelado:
            self._voltar_ao_pronto()
            self.discos.mostrar(depois, antes)
            self._dizer(
                f"Limpeza cancelada. {formatar_tamanho(liberado)} liberados.", "aviso"
            )
        else:
            self.medidor.mostrar(numero=liberado)
            self.medidor.mudar(FEITO, com_aviso)
            self.discos.mostrar(depois, antes)
            self._estado_botao("Concluir")
            if com_aviso:
                self._dizer("Concluída com avisos. Veja em Detalhes.", "aviso")
            else:
                extra = f" {ignorados} em uso ficaram." if ignorados else ""
                self._dizer(
                    f"Pronto!{extra} Total até hoje: {formatar_tamanho(total)}."
                )
        self.page.update()

    async def _limpar_um(
        self, cartao: Cartao, pesos: list[float], alvo: list[float], antes: int
    ) -> tuple[Resultado, Exception | None]:
        """Limpa numa thread enquanto o cartão e o círculo acompanham."""
        feitos = [0, 0]  # arquivos, bytes

        def progresso(tamanho: int):
            feitos[0] += 1
            feitos[1] += tamanho

        i = cartao.indice
        inicial = cartao.bytes
        comeco = time.monotonic()
        tarefa = asyncio.create_task(
            asyncio.to_thread(
                limpador.limpar, cartao.cat, self.cancelar, progresso, cartao.fora
            )
        )
        while True:
            pronto, _ = await asyncio.wait({tarefa}, timeout=0.06)
            # Limpezas instantâneas ainda avançam de forma visível.
            ritmo = min(1.0, (time.monotonic() - comeco) / CATEGORIA_MINIMA)
            real = 1.0 if pronto else min(1.0, feitos[0] / max(1, cartao.arquivos))
            fracao = min(real, ritmo)
            alvo[i] = pesos[i] * fracao
            self.medidor.mostrar(list(alvo), antes + feitos[1] * ritmo)
            cartao.preencher(fracao)
            cartao.tamanho.value = formatar_tamanho(max(0, inicial - feitos[1] * ritmo))
            cartao.update()
            if pronto and fracao >= 1:
                break
            if pronto:
                await asyncio.sleep(0.04)
        try:
            res, falha = tarefa.result(), None
        except Exception as exc:
            res, falha = Resultado(), exc
        self.medidor.mostrar(numero=antes + res.bytes)
        cartao.concluir(falha is None and not self.cancelar.is_set())
        cartao.update()
        return res, falha

    def _relatar(self, cartao: Cartao, res: Resultado, falha: Exception | None) -> bool:
        """Anota o resultado e diz se algo merece aviso."""
        nome = cartao.cat.nome
        if falha is not None:
            self._anotar(f"{nome}: falhou ({falha})", "aviso")
            return True
        if res.sem_acesso:
            self._anotar(f"{nome}: parte sem permissão de acesso", "aviso")
        for aviso in res.avisos:
            self._anotar(f"{nome}: {aviso}", "aviso")
        for nota in res.notas:
            self._anotar(f"{nome}: {nota}")
        em_uso = f", {res.ignorados} em uso" if res.ignorados else ""
        self._anotar(
            f"{nome}: {formatar_tamanho(res.bytes)}, {res.arquivos} apagado(s){em_uso}",
            "texto",
        )
        return res.sem_acesso or bool(res.avisos)

    # --------------------------------------------------------------- outros

    def _anotar(self, mensagem: str, cor: str = "apagado"):
        texto = ft.Text(
            f"{time.strftime('%H:%M:%S')}  {mensagem}",
            size=12,
            font_family="Consolas",
            selectable=True,
        )
        self.log.controls.append(self.estilo.usar(texto, color=cor))

    def _dizer(self, mensagem: str, cor: str = "apagado"):
        self.situacao.value = mensagem
        self.estilo.usar(self.situacao, color=cor)

    def _estado_botao(self, texto: str, discreto: bool = False):
        self.botao_texto.value = texto
        self.estilo.usar(self.botao, bgcolor="ativo" if discreto else "destaque")
        self.estilo.usar(self.botao_texto, color="destaque" if discreto else "fundo")

    def _apertar(self, valor: bool):
        self.botao.scale = 0.985 if valor else 1

    def _abrir_menu(self, valor: bool):
        self.fora_do_menu.visible = valor
        self.menu.abrir(valor)
        self.page.update()

    def _escolher_tema(self, tema: str):
        self.estilo.trocar(tema)
        self.menu.pintar()
        self._modo_claro()
        self.medidor.acordar()
        self.page.update()
        limpador.salvar_tema(tema)

    def _tecla(self, e: ft.KeyboardEvent):
        if e.key != "Escape":
            return
        if self.menu.aberto:
            self._abrir_menu(False)
        for painel in (self.ajuda, self.detalhes, self.grandes, self.partes):
            if painel.aberto:
                painel.abrir(False)

    def _evento_janela(self, e: ft.WindowEvent):
        if e.type in (ft.WindowEventType.BLUR, ft.WindowEventType.MINIMIZE):
            self.medidor.em_foco.clear()
        elif e.type in (ft.WindowEventType.FOCUS, ft.WindowEventType.RESTORE):
            self.medidor.em_foco.set()

    def _minimizar(self, e):
        self.page.window.minimized = True
        self.page.update()

    async def _fechar(self, e):
        self.cancelar.set()
        self.grandes.cancelar.set()
        await self.page.window.close()

    async def _reabrir_admin(self, e):
        if self.ocupado:
            return
        if await asyncio.to_thread(limpador.reabrir_como_admin):
            await self.page.window.close()
        else:
            self._dizer("O Windows não autorizou abrir como administrador.", "aviso")
            self.page.update()


async def main(page: ft.Page):
    await App(page).iniciar()


if __name__ == "__main__":
    if otimizador.ARGUMENTO in sys.argv:
        otimizador.limpeza_agendada()
    else:
        if getattr(sys, "frozen", False):
            # Usa a janela que vem no pacote, em vez de baixar uma.
            os.environ["FLET_VIEW_PATH"] = str(Path(sys._MEIPASS) / "janela")
        ft.run(main)
