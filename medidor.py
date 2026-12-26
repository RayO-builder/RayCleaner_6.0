"""Círculo colorido, logo, lupa e efeitos do topo da janela."""

import asyncio
from contextlib import contextmanager, suppress
import ctypes
import math
import random
import time

import flet as ft
import flet.canvas as cv

from limpador import formatar_tamanho
from temas import Estilo, misturar

LARGURA, ALTURA = 484, 222
CX, CY, RAIO = LARGURA / 2, 109, 99
TRACO = 9
FENDA = 0.032  # radianos entre fatias
FATIA_MINIMA = 0.014
LOGO = 80
LENTE = 46
ZOOM = 1.9
RESPIROS_POR_SEGUNDO = 12
QUADRO = 1 / 60
DESCANSO = 20  # segundos sem uso até a logo parar de respirar
DESTAQUE = 0.3  # segundos para uma fatia crescer e as outras apagarem

ANALISANDO, PRONTO, LIMPANDO, FEITO = range(4)


@contextmanager
def _relogio_preciso():
    """O relógio padrão do Windows anda de 15 em 15 ms e limitaria a animação
    a uns 32 quadros por segundo. Só fica ligado enquanto algo se move."""
    winmm = ctypes.windll.winmm
    winmm.timeBeginPeriod(1)
    try:
        yield
    finally:
        winmm.timeEndPeriod(1)


def dividir(valores: list[int]) -> list[float]:
    """Fração de cada valor no círculo; os minúsculos ganham uma fatia visível."""
    total = sum(valores)
    if total <= 0:
        return [0.0] * len(valores)
    partes = [max(FATIA_MINIMA, v / total) if v > 0 else 0.0 for v in valores]
    soma = sum(partes)
    return [p / soma for p in partes]


def _suavizar(p: float) -> float:
    """Começa e termina devagar."""
    return p * p * (3 - 2 * p)


def _traco(cor: str, largura: float, opacidade: float = 1, redondo: bool = False):
    return ft.Paint(
        color=ft.Colors.with_opacity(opacidade, cor),
        stroke_width=largura,
        style=ft.PaintingStyle.STROKE,
        stroke_cap=ft.StrokeCap.ROUND if redondo else ft.StrokeCap.BUTT,
    )


def _cheio(cor: str, opacidade: float = 1):
    return ft.Paint(
        color=ft.Colors.with_opacity(max(0.0, min(1.0, opacidade)), cor),
        style=ft.PaintingStyle.FILL,
    )


def _arco(inicio: float, abertura: float, paint: ft.Paint) -> cv.Arc:
    return cv.Arc(
        CX - RAIO,
        CY - RAIO,
        width=RAIO * 2,
        height=RAIO * 2,
        start_angle=inicio - math.pi / 2,
        sweep_angle=abertura,
        paint=paint,
    )


def _estrela(x: float, y: float, r: float, paint: ft.Paint) -> cv.Path:
    d = r * 0.16
    P = cv.Path
    return P(
        [
            P.MoveTo(x, y - r),
            P.QuadraticTo(x + d, y - d, x + r, y),
            P.QuadraticTo(x + d, y + d, x, y + r),
            P.QuadraticTo(x - d, y + d, x - r, y),
            P.QuadraticTo(x - d, y - d, x, y - r),
            P.Close(),
        ],
        paint=paint,
    )


class Medidor(ft.GestureDetector):
    """Desenha a 60 quadros/s enquanto algo se move e dorme quando para."""

    def __init__(self, estilo: Estilo, logo: str, quantas: int, ao_apontar):
        self.estilo = estilo
        self.ao_apontar = ao_apontar
        self.modo = ANALISANDO
        self.com_aviso = False
        self.fatias_alvo = [0.0] * quantas
        self.fatias = [0.0] * quantas
        self.numero_alvo = 0.0
        self.numero = 0.0
        self.apontada = -1

        self._giro = 0.0
        self._lupa = 1.0
        self._ponta = 1.0
        self._realce = [0.0] * quantas  # quanto cada fatia está destacada
        self._foco = 0.0  # quanto as demais estão apagadas
        self._verde = 0.0
        self._inicio_feito = 0.0
        self._particulas: list[list[float]] = []
        self._tinta = dict(estilo.cores)
        self._acordar = asyncio.Event()
        self._usado = asyncio.Event()
        self._ultimo_uso = time.monotonic()
        self.em_foco = asyncio.Event()
        self.em_foco.set()
        self._loop = asyncio.get_running_loop()

        self.tela = cv.Canvas(width=LARGURA, height=ALTURA)
        self.mascara = ft.ShaderMask(
            shader=self._gradiente(0),
            blend_mode=ft.BlendMode.SRC_IN,
            content=ft.Image(src=logo, width=LOGO, height=LOGO),
        )
        self.lupa_logo = ft.Image(
            src=logo,
            width=LOGO * ZOOM,
            height=LOGO * ZOOM,
            color_blend_mode=ft.BlendMode.SRC_IN,
        )
        self.lupa_vidro = ft.Container(
            ft.Stack([self.lupa_logo], clip_behavior=ft.ClipBehavior.HARD_EDGE),
            width=LENTE,
            height=LENTE,
            border_radius=LENTE / 2,
            clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
        )
        self.lupa_moldura = ft.Container(
            self.lupa_vidro, padding=3, border_radius=LENTE, left=0, top=0
        )
        self.lupa_cabo = ft.Container(
            width=21,
            height=9,
            border_radius=5,
            left=40,
            top=43,
            rotate=ft.Rotate(math.pi / 4),
        )
        self.lupa = ft.Stack(
            [self.lupa_cabo, self.lupa_moldura],
            width=66,
            height=66,
            left=0,
            top=0,
            clip_behavior=ft.ClipBehavior.NONE,
        )
        self.caixa_logo = ft.Container(
            ft.Stack(
                [self.mascara, self.lupa],
                width=LOGO,
                height=LOGO,
                clip_behavior=ft.ClipBehavior.NONE,
            ),
            width=LOGO,
            height=LOGO,
            scale=1,
        )
        self.texto = ft.Text(
            formatar_tamanho(0), size=27, weight=ft.FontWeight.BOLD, height=36
        )
        self.legenda = estilo.usar(
            ft.Text("analisando", size=12, no_wrap=True), color="apagado"
        )
        super().__init__(
            content=ft.Stack(
                [
                    self.tela,
                    ft.Container(
                        ft.Column(
                            [self.caixa_logo, self.texto, self.legenda],
                            spacing=2,
                            alignment=ft.MainAxisAlignment.CENTER,
                            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                        width=LARGURA,
                        height=CY * 2,
                    ),
                ],
                width=LARGURA,
                height=ALTURA,
            ),
            hover_interval=16,
            on_enter=self._passou,
            on_hover=self._passou,
            on_exit=lambda e: self.ao_apontar(-1),
        )

    # -------------------------------------------------------------- comandos

    def acordar(self):
        self._ultimo_uso = time.monotonic()
        self._loop.call_soon_threadsafe(self._acordar.set)
        self._loop.call_soon_threadsafe(self._usado.set)

    def mudar(self, modo: int, com_aviso: bool = False):
        self.modo = modo
        self.com_aviso = com_aviso
        if modo == FEITO:
            self._inicio_feito = time.monotonic()
        self.acordar()

    def mostrar(self, fatias: list[float] | None = None, numero: float | None = None):
        if fatias is not None:
            self.fatias_alvo = fatias
        if numero is not None:
            self.numero_alvo = numero
        self.acordar()

    def apontar(self, indice: int):
        self.apontada = indice
        self.acordar()

    def chegou(self) -> bool:
        return all(
            abs(a - b) < 0.012 for a, b in zip(self.fatias, self.fatias_alvo)
        )

    def _passou(self, e: ft.HoverEvent):
        dx, dy = e.local_position.x - CX, e.local_position.y - CY
        achada = -1
        if abs(math.hypot(dx, dy) - RAIO) < 14:
            volta = (math.atan2(dy, dx) + math.pi / 2) % math.tau / math.tau
            fim = 0.0
            for i, f in enumerate(self.fatias):
                fim += f
                if f > 0 and volta < fim:
                    achada = i
                    break
        self.ao_apontar(achada)

    # ------------------------------------------------------------- animação

    async def animar(self):
        # Ao fechar a janela o Flet encerra a sessão no meio de um quadro.
        with suppress(RuntimeError):
            await asyncio.gather(self._rodar(), self._respirar())

    async def _respirar(self):
        """Poucos quadros de propósito: uma animação contínua do Flet aqui
        ocupava mais de meio núcleo do processador com o app parado."""
        fase = 0.0
        while True:
            await self.em_foco.wait()
            fase += 1 / (RESPIROS_POR_SEGUNDO * 4)
            if fase >= 1:  # no fim do ciclo a logo está no tamanho normal
                fase = 0.0
                if time.monotonic() - self._ultimo_uso > DESCANSO:
                    self._usado.clear()
                    await self._usado.wait()
            self.caixa_logo.scale = 1.0175 - 0.0175 * math.cos(fase * math.tau)
            self.caixa_logo.update()
            await asyncio.sleep(1 / RESPIROS_POR_SEGUNDO)

    async def _rodar(self):
        antes = time.monotonic()
        while True:
            with _relogio_preciso():
                mexendo = True
                while mexendo:
                    self._acordar.clear()
                    agora = time.monotonic()
                    mexendo = self._avancar(min(0.06, agora - antes), agora)
                    antes = agora
                    self._desenhar(agora)
                    gasto = time.monotonic() - agora
                    await asyncio.sleep(max(0.001, QUADRO - gasto))
            await self._acordar.wait()
            antes = time.monotonic()

    def _avancar(self, dt: float, agora: float) -> bool:
        """Aproxima tudo do alvo. Retorna False quando não há mais movimento."""
        k = 1 - math.exp(-dt / 0.15)
        parado = True

        def rumo(valor: float, alvo: float, perto: float = 0.002) -> float:
            nonlocal parado
            if abs(alvo - valor) <= perto:
                return alvo
            parado = False
            return valor + (alvo - valor) * k

        def passo(valor: float, alvo: float) -> float:
            nonlocal parado
            if valor == alvo:
                return alvo
            parado = False
            anda = dt / DESTAQUE
            return min(alvo, valor + anda) if alvo > valor else max(alvo, valor - anda)

        algum = self.apontada >= 0 and self.fatias_alvo[self.apontada] > 0
        self._foco = passo(self._foco, float(algum))
        for i, realce in enumerate(self._realce):
            self._realce[i] = passo(realce, float(algum and i == self.apontada))

        for i, alvo in enumerate(self.fatias_alvo):
            self.fatias[i] = rumo(self.fatias[i], alvo, 0.0004)
        self.numero = rumo(
            self.numero, self.numero_alvo, max(512, self.numero_alvo * 0.0005)
        )
        self._lupa = rumo(self._lupa, float(self.modo == ANALISANDO), 0.01)
        self._verde = rumo(self._verde, float(self.modo == FEITO), 0.004)
        cheio = sum(self.fatias) > 0.995
        ponta = self.modo in (PRONTO, LIMPANDO) and self.apontada < 0 and not cheio
        self._ponta = rumo(self._ponta, float(self.modo == ANALISANDO or ponta), 0.01)

        for chave, cor in self.estilo.cores.items():
            if self._tinta[chave] != cor:
                parado = False
                nova = misturar(self._tinta[chave], cor, min(1, k * 1.3))
                self._tinta[chave] = cor if nova == self._tinta[chave] else nova

        if self.modo == ANALISANDO:
            self._giro = (self._giro + dt * 5.2) % math.tau
        if self.modo == LIMPANDO:
            for _ in range(random.choice((0, 1, 1, 2))):
                angulo = random.random() * math.tau
                self._particulas.append([angulo, 0.0, 0.7 + random.random() * 0.4])
        for p in self._particulas:
            p[1] += dt / p[2]
        self._particulas = [p for p in self._particulas if p[1] < 1]

        festa = self.modo == FEITO and agora - self._inicio_feito < 1.5
        return bool(
            not parado
            or self.modo in (ANALISANDO, LIMPANDO)
            or self._particulas
            or festa
        )

    def _gradiente(self, agora: float) -> ft.LinearGradient:
        """Pinta a logo: cor do tema, reflexo ao limpar ou verde subindo."""
        cor = self._tinta["destaque"]
        if self._verde > 0:
            final = self._tinta["aviso" if self.com_aviso else "ok"]
            nivel = min(1.0, self._verde * 1.02)
            return ft.LinearGradient(
                colors=[final, final, cor, cor],
                stops=[0, nivel, min(1, nivel + 0.04), 1],
                begin=ft.Alignment.BOTTOM_CENTER,
                end=ft.Alignment.TOP_CENTER,
            )
        if self.modo == LIMPANDO:
            meio = agora / 1.3 % 1 * 1.5 - 0.25
            escuro = misturar(cor, self._tinta["fundo"], 0.85)
            paradas = [min(1.0, max(0.0, meio + d)) for d in (-0.2, 0, 0.2)]
            tons = [cor if p in (0.0, 1.0) and j == 1 else t
                    for j, (t, p) in enumerate(zip((cor, escuro, cor), paradas))]
            return ft.LinearGradient(
                colors=tons,
                stops=paradas,
                begin=ft.Alignment.TOP_LEFT,
                end=ft.Alignment.BOTTOM_RIGHT,
            )
        return ft.LinearGradient(colors=[cor, cor])

    def _desenhar(self, agora: float):
        t = self._tinta
        formas = [cv.Circle(CX, CY, RAIO, _traco(t["trilho"], TRACO))]

        for angulo, vida, _ in self._particulas:
            r = RAIO + 6 + 50 * (1 - vida * vida)
            formas.append(
                cv.Circle(
                    CX + math.cos(angulo) * r,
                    CY + math.sin(angulo) * r,
                    2.2 - vida * 1.2,
                    _cheio(t["destaque"], math.sin(math.pi * vida) * 0.85),
                )
            )

        volta, ultima = 0.0, -1
        for i, fatia in enumerate(self.fatias):
            abertura = fatia * math.tau - FENDA
            if abertura > 0:
                realce = _suavizar(self._realce[i])
                formas.append(
                    _arco(
                        volta * math.tau,
                        abertura,
                        _traco(
                            t[f"fatia{i}"],
                            TRACO + 4 * realce,
                            (1 - 0.72 * _suavizar(self._foco) * (1 - realce))
                            * (1 - self._verde),
                        ),
                    )
                )
                ultima = i
            volta += fatia

        final = t["aviso" if self.com_aviso else "ok"]
        if self._verde > 0:
            formas.append(
                cv.Circle(CX, CY, RAIO, _traco(final, TRACO, self._verde))
            )
        if self.modo == FEITO and not self.com_aviso:
            formas += self._festa(agora - self._inicio_feito, final)

        if self._lupa > 0:
            formas.append(
                _arco(
                    self._giro,
                    math.tau * 0.22,
                    _traco(t["destaque"], TRACO, self._lupa, redondo=True),
                )
            )
        if self._ponta > 0 and (self.modo == ANALISANDO or ultima >= 0):
            if self.modo == ANALISANDO:
                angulo, cor = self._giro + math.tau * 0.22, t["destaque"]
            else:
                angulo, cor = volta * math.tau, t[f"fatia{ultima}"]
            x, y = CX + math.sin(angulo) * RAIO, CY - math.cos(angulo) * RAIO
            formas.append(cv.Circle(x, y, 10, _cheio(cor, 0.25 * self._ponta)))
            formas.append(cv.Circle(x, y, 5.5, _cheio(cor, self._ponta)))

        self.tela.shapes = formas
        self.mascara.shader = self._gradiente(agora)
        self.texto.value = formatar_tamanho(self.numero)
        self.texto.color = misturar(t["destaque"], final, self._verde)
        self._mover_lupa(agora)
        self.tela.update()
        self.caixa_logo.update()
        self.texto.update()

    def _festa(self, passado: float, cor: str) -> list[cv.Shape]:
        formas: list[cv.Shape] = []
        if passado < 1.1:
            p = 1 - (1 - passado / 1.1) ** 2
            formas.append(cv.Circle(CX, CY, RAIO + 32 * p, _traco(cor, 2, 1 - p)))
        for x, y, tamanho, atraso in ((72, -72, 13, 0.15), (-72, -58, 9, 0.3)):
            p = (passado - atraso) / 1.0
            if 0 < p < 1:
                formas.append(
                    _estrela(
                        CX + x * 0.86,
                        CY + y * 0.86,
                        tamanho * math.sin(math.pi * min(1, p * 1.05)),
                        _cheio(cor, min(1, (1 - p) * 2.5)),
                    )
                )
        return formas

    def _mover_lupa(self, agora: float):
        self.lupa.visible = self._lupa > 0
        if not self.lupa.visible:
            return
        t = self._tinta
        x = LOGO / 2 + math.cos(agora * 2.6) * LOGO * 0.36
        y = LOGO / 2 + math.sin(agora * 2.6) * LOGO * 0.36
        centro = LENTE / 2 + 3
        self.lupa.left, self.lupa.top = x - centro, y - centro
        self.lupa.opacity = self._lupa
        self.lupa.scale = 0.4 + 0.6 * self._lupa
        miolo = LENTE / 2 - 2.5  # a moldura ocupa 2,5 px do vidro
        self.lupa_logo.left = miolo - x * ZOOM
        self.lupa_logo.top = miolo - y * ZOOM
        self.lupa_logo.color = t["destaque"]
        self.lupa_vidro.bgcolor = t["cartao"]
        self.lupa_vidro.border = ft.Border.all(2.5, t["destaque"])
        self.lupa_moldura.bgcolor = t["fundo"]
        self.lupa_cabo.bgcolor = t["destaque"]
        self.lupa_cabo.border = ft.Border.all(1.5, t["fundo"])
