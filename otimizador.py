"""Otimização: programas de inicialização, arquivos grandes e agendamento."""

import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import heapq
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import threading
import time
from typing import Callable
import winreg
from xml.sax.saxutils import escape

import limpador

MB = 1024 * 1024

# --------------------------------------------------------------------------
# Programas que iniciam com o Windows
# --------------------------------------------------------------------------

_ATUAL = r"Software\Microsoft\Windows\CurrentVersion"
_APROVADOS = _ATUAL + r"\Explorer\StartupApproved"
_PASTA_INICIAR = "Microsoft/Windows/Start Menu/Programs/Startup"
_64 = winreg.KEY_WOW64_64KEY
HKCU, HKLM = winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE

# (raiz, chave com os programas, lista de aprovados)
CHAVES_INICIO = (
    (HKCU, _ATUAL + r"\Run", "Run"),
    (HKLM, _ATUAL + r"\Run", "Run"),
    (HKLM, r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Run", "Run32"),
)
PASTAS_INICIO = (
    (HKCU, limpador.ROAMING / _PASTA_INICIAR),
    (HKLM, limpador.PROGRAMDATA / _PASTA_INICIAR),
)
PROTEGIDOS = {"SecurityHealth"}  # ícone da Segurança do Windows


@dataclass(frozen=True)
class Inicio:
    raiz: int
    lista: str
    chave: str  # nome exato usado pelo Windows
    comando: str
    ligado: bool

    @property
    def nome(self) -> str:
        nome = self.chave.removesuffix(".lnk")
        return re.sub(r"(AutoLaunch)?_[0-9A-Fa-f]{32}$", "", nome)

    @property
    def precisa_admin(self) -> bool:
        return self.raiz == HKLM


def _valores(raiz: int, caminho: str) -> dict[str, object]:
    try:
        with winreg.OpenKey(raiz, caminho, 0, winreg.KEY_READ | _64) as chave:
            quantos = winreg.QueryInfoKey(chave)[1]
            return {n: v for n, v, _ in (winreg.EnumValue(chave, i) for i in range(quantos))}
    except OSError:
        return {}


def _ligado(marca: object) -> bool:
    """O Windows guarda 12 bytes; o primeiro é ímpar quando está desligado."""
    return not (isinstance(marca, bytes) and marca and marca[0] & 1)


def listar_inicio() -> list[Inicio]:
    achados = []
    for raiz, caminho, lista in CHAVES_INICIO:
        marcas = _valores(raiz, rf"{_APROVADOS}\{lista}")
        for nome, comando in _valores(raiz, caminho).items():
            if nome and nome not in PROTEGIDOS:
                achados.append(
                    Inicio(raiz, lista, nome, str(comando), _ligado(marcas.get(nome)))
                )
    for raiz, pasta in PASTAS_INICIO:
        marcas = _valores(raiz, rf"{_APROVADOS}\StartupFolder")
        try:
            arquivos = [p for p in pasta.iterdir() if p.name.lower() != "desktop.ini"]
        except OSError:
            continue
        for p in arquivos:
            achados.append(
                Inicio(raiz, "StartupFolder", p.name, str(p), _ligado(marcas.get(p.name)))
            )
    return sorted(achados, key=lambda i: (not i.ligado, i.nome.lower()))


def mudar_inicio(item: Inicio, ligar: bool) -> bool:
    """Liga ou desliga como o Gerenciador de Tarefas: nada é apagado."""
    if ligar:
        marca = bytes([2]) + bytes(11)
    else:
        # Data do desligamento, em intervalos de 100 ns desde 1601.
        quando = int((time.time() + 11644473600) * 10_000_000)
        marca = bytes([3, 0, 0, 0]) + quando.to_bytes(8, "little")
    try:
        with winreg.CreateKeyEx(
            item.raiz, rf"{_APROVADOS}\{item.lista}", 0, winreg.KEY_SET_VALUE | _64
        ) as chave:
            winreg.SetValueEx(chave, item.chave, 0, winreg.REG_BINARY, marca)
    except OSError:
        return False
    return True


# --------------------------------------------------------------------------
# Arquivos grandes
# --------------------------------------------------------------------------

MINIMO_GRANDE = 100 * MB
MAXIMO_GRANDES = 50
_FORA_DA_RAIZ = {
    "windows",
    "$recycle.bin",
    "system volume information",
    "pagefile.sys",
    "hiberfil.sys",
    "swapfile.sys",
}
# Arquivos do OneDrive que só existem na nuvem não ocupam o disco.
_SO_NA_NUVEM = stat.FILE_ATTRIBUTE_OFFLINE | 0x400000


def procurar_grandes(
    raiz: Path,
    cancelar: threading.Event,
    progresso: Callable[[int], None] | None = None,
    minimo: int = MINIMO_GRANDE,
) -> list[tuple[int, str]]:
    """Os maiores arquivos de `raiz`, do maior para o menor. Só lê."""
    maiores: list[tuple[int, str]] = []
    pastas = [str(raiz)]
    no_disco = raiz == Path(raiz.anchor)
    vistos = 0
    while pastas and not cancelar.is_set():
        pasta = pastas.pop()
        try:
            with os.scandir(pasta) as it:
                entradas = list(it)
        except OSError:
            continue
        for ent in entradas:
            if no_disco and ent.name.lower() in _FORA_DA_RAIZ:
                continue
            try:
                if ent.is_symlink() or ent.is_junction():
                    continue
                if ent.is_dir(follow_symlinks=False):
                    pastas.append(ent.path)
                    continue
                info = ent.stat(follow_symlinks=False)
            except OSError:
                continue
            vistos += 1
            if info.st_size < minimo or info.st_file_attributes & _SO_NA_NUVEM:
                continue
            heapq.heappush(maiores, (info.st_size, ent.path))
            if len(maiores) > MAXIMO_GRANDES:
                heapq.heappop(maiores)
        no_disco = False
        if progresso is not None:
            progresso(vistos)
    return sorted(maiores, reverse=True)


def _pastas_pessoais() -> set[Path]:
    """Documentos, Downloads, etc., mesmo que o usuário as tenha mudado de lugar."""
    valores = _valores(HKCU, _ATUAL + r"\Explorer\Shell Folders").values()
    pastas = {Path(v) for v in valores if isinstance(v, str) and Path(v).is_absolute()}
    if os.environ.get("OneDrive"):
        pastas.add(Path(os.environ["OneDrive"]))
    casa = Path.home()
    nomes = "Desktop Documents Downloads Pictures Music Videos AppData/LocalLow".split()
    return pastas | {casa, *(casa / n for n in nomes)}


def motivo_protegido(caminho: str) -> str:
    """Por que este arquivo ou pasta não pode ser apagado; vazio se pode."""
    try:
        alvo = Path(caminho).resolve()
        programas = {
            Path(os.environ[v]).resolve()
            for v in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432")
            if os.environ.get(v)
        }
        windows = limpador.WINDOWS.resolve()
        pessoais = {p.resolve() for p in _pastas_pessoais()}
        dados = {
            p.resolve()
            for p in (limpador.LOCAL, limpador.ROAMING, limpador.PROGRAMDATA)
        }
        proprio = Path(
            sys.executable if getattr(sys, "frozen", False) else __file__
        ).resolve()
    except OSError:
        return "Não deu para conferir"
    if alvo == Path(alvo.anchor):
        return "É o disco inteiro"
    if alvo == windows or windows in alvo.parents:
        return "Faz parte do Windows"
    if any(p == alvo or p in alvo.parents for p in programas):
        return "Programa instalado: desinstale"
    if alvo in proprio.parents or alvo == proprio:
        return "O RayCleaner está nesta pasta"
    usuarios = Path.home().resolve().parent
    if alvo.parent == usuarios:
        return "É a pasta de um usuário"
    for p in pessoais | dados | programas | {windows}:
        if alvo == p or alvo in p.parents:
            return "Pasta protegida"
    return ""


def medir_pasta(pasta: str, cancelar: threading.Event) -> tuple[int, int]:
    """(bytes, arquivos) de tudo que está dentro. Só lê."""
    tamanho = arquivos = 0
    pastas = [pasta]
    while pastas and not cancelar.is_set():
        try:
            with os.scandir(pastas.pop()) as it:
                entradas = list(it)
        except OSError:
            continue
        for ent in entradas:
            try:
                if ent.is_symlink() or ent.is_junction():
                    continue
                if ent.is_dir(follow_symlinks=False):
                    pastas.append(ent.path)
                else:
                    tamanho += ent.stat(follow_symlinks=False).st_size
                    arquivos += 1
            except OSError:
                continue
    return tamanho, arquivos


class _SHFILEOPSTRUCTW(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("wFunc", wintypes.UINT),
        ("pFrom", wintypes.LPCWSTR),
        ("pTo", wintypes.LPCWSTR),
        ("fFlags", wintypes.WORD),
        ("fAnyOperationsAborted", wintypes.BOOL),
        ("hNameMappings", wintypes.LPVOID),
        ("lpszProgressTitle", wintypes.LPCWSTR),
    ]


# Silencioso, com desfazer. O último faz o Windows avisar quando o item não
# cabe na Lixeira e seria apagado de vez.
_PARA_LIXEIRA = 0x4 | 0x10 | 0x40 | 0x400 | 0x4000


def _enviar_a_lixeira(caminho: str) -> bool:
    op = _SHFILEOPSTRUCTW()
    op.wFunc = 3  # apagar
    op.pFrom = caminho + "\0"  # a lista termina com dois nulos
    op.fFlags = _PARA_LIXEIRA
    codigo = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    return codigo == 0 and not op.fAnyOperationsAborted


def mandar_para_lixeira(caminho: str) -> bool:
    """Move um arquivo ou pasta para a Lixeira. Recusa o que é protegido."""
    if motivo_protegido(caminho) or not os.path.exists(caminho):
        return False
    return _enviar_a_lixeira(caminho) and not os.path.exists(caminho)


def mostrar_na_pasta(caminho: str) -> bool:
    if not os.path.exists(caminho):
        return False
    subprocess.Popen(f'explorer /select,"{caminho}"')
    return True


# --------------------------------------------------------------------------
# Limpeza agendada
# --------------------------------------------------------------------------

ARGUMENTO = "--limpeza-agendada"
TAREFA = "RayCleaner - limpeza agendada"
# Só o que é seguro apagar sem ninguém olhando e sem administrador.
CATEGORIAS_AGENDADAS = ("temp_usuario", "erros")
DESLIGADA, SEMANAL, MENSAL = "desligada", "semanal", "mensal"

_QUANDO = {
    SEMANAL: "<ScheduleByWeek><WeeksInterval>1</WeeksInterval>"
    "<DaysOfWeek><Sunday/></DaysOfWeek></ScheduleByWeek>",
    MENSAL: "<ScheduleByMonth><DaysOfMonth><Day>1</Day></DaysOfMonth><Months>"
    + "".join(
        f"<{m}/>"
        for m in "January February March April May June July August September "
        "October November December".split()
    )
    + "</Months></ScheduleByMonth>",
}


def _comando() -> tuple[str, str]:
    if getattr(sys, "frozen", False):
        return sys.executable, ARGUMENTO
    # pythonw não abre uma janela preta durante a limpeza.
    python = Path(sys.executable)
    sem_janela = python.with_name("pythonw.exe")
    script = Path(__file__).resolve().with_name("interface.py")
    return (
        str(sem_janela if sem_janela.exists() else python),
        subprocess.list2cmdline([str(script), ARGUMENTO]),
    )


def _xml_tarefa(frequencia: str, inicio: str = "2026-01-01T12:00:00") -> str:
    programa, argumentos = _comando()
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <Triggers><CalendarTrigger><StartBoundary>{inicio}</StartBoundary>
    {_QUANDO[frequencia]}</CalendarTrigger></Triggers>
  <Principals><Principal id="Author"><LogonType>InteractiveToken</LogonType>
    <RunLevel>LeastPrivilege</RunLevel></Principal></Principals>
  <Settings><MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <ExecutionTimeLimit>PT1H</ExecutionTimeLimit></Settings>
  <Actions Context="Author"><Exec><Command>{escape(programa)}</Command>
    <Arguments>{escape(argumentos)}</Arguments></Exec></Actions>
</Task>"""


def _schtasks(*args: str) -> tuple[bool, str]:
    try:
        r = subprocess.run(
            ["schtasks", *args],
            capture_output=True,
            text=True,
            encoding="oem",
            errors="replace",
            timeout=20,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.SubprocessError):
        return False, ""
    return r.returncode == 0, r.stdout


def ler_agenda(tarefa: str = TAREFA) -> str:
    existe, xml = _schtasks("/Query", "/TN", tarefa, "/XML")
    if not existe:
        return DESLIGADA
    return MENSAL if "<ScheduleByMonth>" in xml else SEMANAL


def agendar(frequencia: str, tarefa: str = TAREFA, inicio: str | None = None) -> bool:
    if frequencia == DESLIGADA:
        if ler_agenda(tarefa) == DESLIGADA:
            return True
        return _schtasks("/Delete", "/TN", tarefa, "/F")[0]
    xml = _xml_tarefa(frequencia, inicio) if inicio else _xml_tarefa(frequencia)
    fd, arquivo = tempfile.mkstemp(suffix=".xml")
    try:
        with os.fdopen(fd, "w", encoding="utf-16") as f:
            f.write(xml)
        return _schtasks("/Create", "/TN", tarefa, "/XML", arquivo, "/F")[0]
    finally:
        os.unlink(arquivo)


def limpeza_agendada() -> int:
    """Roda sem janela, chamada pelo Agendador de Tarefas."""
    liberado = 0
    for cat in limpador.CATEGORIAS:
        if cat.id in CATEGORIAS_AGENDADAS:
            liberado += limpador.limpar(cat).bytes
    limpador.somar_historico(liberado, agendada=True)
    return liberado
