"""Motor de limpeza do RayCleaner 6.0 (não depende da interface)."""

import ctypes
from ctypes import wintypes
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import threading
import time
import winreg
from typing import Callable, Iterator

# Arquivos temporários mais novos que isto são poupados: podem pertencer a
# uma instalação ou programa em andamento.
IDADE_MINIMA_TEMP = 24 * 60 * 60
# Falhas recentes ainda podem ajudar a descobrir um defeito.
IDADE_MINIMA_DESPEJO = 7 * 24 * 60 * 60

SHERB_SILENCIOSO = 0x1 | 0x2 | 0x4  # sem confirmação, sem progresso, sem som

LOCAL = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local"))
ROAMING = Path(os.environ.get("APPDATA", Path.home() / "AppData/Roaming"))
WINDOWS = Path(os.environ.get("SystemRoot", r"C:\Windows"))
PROGRAMDATA = Path(os.environ.get("ProgramData", r"C:\ProgramData"))
ARQUIVO_HISTORICO = LOCAL / "RayCleaner" / "historico.json"
ARQUIVO_CONFIG = LOCAL / "RayCleaner" / "config.json"
MAXIMO_REGISTROS = 100


@dataclass(frozen=True)
class Alvo:
    """Uma pasta a limpar. A própria pasta nunca é apagada, só o conteúdo."""

    pasta: Path
    padrao: str = "*"
    recursivo: bool = True
    idade_minima: int = 0


@dataclass(frozen=True)
class Parte:
    """Um pedaço de uma categoria que pode ser escolhido sozinho."""

    id: str
    nome: str
    alvos: Callable[[], list[Alvo]]
    exes: tuple[str, ...] = ()  # abertos, impedem a limpeza
    precisa_admin: bool = False


@dataclass(frozen=True)
class Categoria:
    id: str
    nome: str
    descricao: str
    alvos: Callable[[], list[Alvo]] = list
    marcada: bool = False
    precisa_admin: bool = False
    partes: tuple[Parte, ...] = ()
    grupo: str = "Sistema"
    risco: str = "seguro"  # seguro, recria ou sem_volta


@dataclass
class Resultado:
    bytes: int = 0
    arquivos: int = 0
    ignorados: int = 0
    sem_acesso: bool = False
    avisos: list[str] = field(default_factory=list)
    abertos: list[str] = field(default_factory=list)  # programas a fechar
    notas: list[str] = field(default_factory=list)  # informam, não são problema


# --------------------------------------------------------------------------
# Categorias
# --------------------------------------------------------------------------

NAVEGADORES_CHROMIUM = {
    "Chrome": ("chrome.exe", LOCAL / "Google/Chrome/User Data"),
    "Edge": ("msedge.exe", LOCAL / "Microsoft/Edge/User Data"),
    "Brave": ("brave.exe", LOCAL / "BraveSoftware/Brave-Browser/User Data"),
}
PERFIS_FIREFOX = LOCAL / "Mozilla/Firefox/Profiles"
PASTAS_CACHE = ("Cache", "Code Cache", "GPUCache")


class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", wintypes.LONG),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * 260),
    ]


# Instância própria: não mexe nas assinaturas de quem usa ctypes.windll.
_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
_k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
for _funcao in (_k32.Process32FirstW, _k32.Process32NextW):
    _funcao.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
    _funcao.restype = wintypes.BOOL
_k32.CloseHandle.argtypes = [wintypes.HANDLE]


def _processos_abertos() -> set[str] | None:
    """Nomes dos processos em execução, ou None se não foi possível listar."""
    foto = _k32.CreateToolhelp32Snapshot(0x2, 0)
    if foto is None or foto == ctypes.c_void_p(-1).value:
        return None
    nomes = set()
    try:
        entrada = _PROCESSENTRY32W()
        entrada.dwSize = ctypes.sizeof(entrada)
        tem = _k32.Process32FirstW(foto, ctypes.byref(entrada))
        while tem:
            nomes.add(entrada.szExeFile.lower())
            tem = _k32.Process32NextW(foto, ctypes.byref(entrada))
    finally:
        _k32.CloseHandle(foto)
    return nomes or None


def _caches(base: Path, nivel: str = "*/") -> list[Alvo]:
    return [Alvo(p) for c in PASTAS_CACHE for p in base.glob(f"{nivel}{c}")]


def _chromium(nome: str) -> Parte:
    exe, base = NAVEGADORES_CHROMIUM[nome]
    return Parte(nome.lower(), nome, lambda: _caches(base), (exe,))


def _teams() -> list[Alvo]:
    novo = "MSTeams_*/LocalCache/Microsoft/MSTeams/EBWebView"
    alvos = [a for p in (LOCAL / "Packages").glob(novo) for a in _caches(p)]
    return alvos + _caches(ROAMING / "Microsoft/Teams", "")


def _atualizacao_pendente() -> bool:
    """O Windows ainda vai usar os arquivos baixados no próximo reinício."""
    chave = (
        r"SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate"
        r"\Auto Update\RebootRequired"
    )
    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, chave))
    except FileNotFoundError:
        return False
    except OSError:
        return True
    return True


NAVEGADORES = (
    *map(_chromium, NAVEGADORES_CHROMIUM),
    Parte(
        "firefox",
        "Firefox",
        lambda: [Alvo(p) for p in PERFIS_FIREFOX.glob("*/cache2")],
        ("firefox.exe",),
    ),
)
SOBRAS = (
    Parte(
        "update",
        "Windows Update",
        lambda: [
            Alvo(
                WINDOWS / "SoftwareDistribution/Download",
                idade_minima=IDADE_MINIMA_TEMP,
            )
        ],
        ("tiworker.exe",),  # instalando uma atualização agora
        precisa_admin=True,
    ),
    Parte(
        "logs",
        "Logs do Windows",
        lambda: [
            Alvo(WINDOWS / "Logs" / pasta, padrao, False, IDADE_MINIMA_TEMP)
            for pasta in ("CBS", "DISM")
            for padrao in ("*.log", "*.cab")
        ],
        precisa_admin=True,
    ),
    Parte("teams", "Microsoft Teams", _teams, ("ms-teams.exe", "teams.exe")),
)


CATEGORIAS = [
    Categoria(
        "temp_usuario",
        "Temporários do usuário",
        "Sobras de programas com mais de 24 h",
        lambda: [
            Alvo(
                Path(os.environ.get("TEMP", LOCAL / "Temp")),
                idade_minima=IDADE_MINIMA_TEMP,
            )
        ],
        marcada=True,
    ),
    Categoria(
        "temp_sistema",
        "Temporários do sistema",
        "Sobras do Windows com mais de 24 h",
        lambda: [Alvo(WINDOWS / "Temp", idade_minima=IDADE_MINIMA_TEMP)],
        marcada=True,
        precisa_admin=True,
    ),
    Categoria(
        "erros",
        "Relatórios de erro",
        "Registros de programas que travaram",
        lambda: [
            Alvo(LOCAL / "CrashDumps"),
            Alvo(LOCAL / "Microsoft/Windows/WER/ReportArchive"),
            Alvo(LOCAL / "Microsoft/Windows/WER/ReportQueue"),
            Alvo(PROGRAMDATA / "Microsoft/Windows/WER/ReportArchive"),
            Alvo(PROGRAMDATA / "Microsoft/Windows/WER/ReportQueue"),
        ],
        marcada=True,
    ),
    Categoria(
        "sobras",
        "Windows Update, logs e Teams",
        "Downloads já usados, registros e cache",
        partes=SOBRAS,
    ),
    Categoria(
        "recentes",
        "Itens recentes",
        "Só os atalhos; itens fixados ficam",
        lambda: [Alvo(ROAMING / "Microsoft/Windows/Recent", "*.lnk", False)],
        grupo="Dia a dia",
    ),
    Categoria(
        "miniaturas",
        "Miniaturas",
        "O Windows recria quando precisar",
        lambda: [
            Alvo(LOCAL / "Microsoft/Windows/Explorer", "thumbcache_*.db", False)
        ],
        grupo="Dia a dia",
        risco="recria",
    ),
    Categoria(
        "navegadores",
        "Cache dos navegadores",
        "Não apaga senhas, histórico nem logins",
        partes=NAVEGADORES,
        grupo="Dia a dia",
        risco="recria",
    ),
    Categoria(
        "lixeira",
        "Lixeira",
        "Apaga de vez, sem recuperação",
        grupo="Dia a dia",
        risco="sem_volta",
    ),
    Categoria(
        "prefetch",
        "Prefetch",
        "Pode deixar a próxima abertura mais lenta",
        lambda: [Alvo(WINDOWS / "Prefetch", "*.pf", False)],
        precisa_admin=True,
        grupo="Avançado",
        risco="recria",
    ),
    Categoria(
        "despejos",
        "Despejos de falha do Windows",
        "Só falhas com mais de 7 dias",
        lambda: [
            Alvo(WINDOWS / "LiveKernelReports", "*.dmp", True, IDADE_MINIMA_DESPEJO),
            Alvo(WINDOWS / "Minidump", "*.dmp", False, IDADE_MINIMA_DESPEJO),
            Alvo(WINDOWS, "MEMORY.DMP", False, IDADE_MINIMA_DESPEJO),
        ],
        precisa_admin=True,
        grupo="Avançado",
        risco="sem_volta",
    ),
]


# --------------------------------------------------------------------------
# Varredura e remoção
# --------------------------------------------------------------------------


def _alvo_seguro(alvo: Alvo) -> bool:
    """Numa pasta protegida só vale apontar um arquivo pelo nome exato."""
    if not alvo.recursivo and not any(c in alvo.padrao for c in "*?["):
        return alvo.pasta == WINDOWS or _pasta_segura(alvo.pasta)
    return _pasta_segura(alvo.pasta)


def _pasta_segura(pasta: Path) -> bool:
    """Recusa raízes de disco, a pasta do usuário e tudo que as contém."""
    try:
        real = pasta.resolve()
        casa = Path.home().resolve()
        win = WINDOWS.resolve()
    except OSError:
        return False
    if real == Path(real.anchor):
        return False
    return not any(real == p or real in p.parents for p in (casa, win, LOCAL, ROAMING))


def _pastas_protegidas() -> set[str]:
    """Se o app foi extraído dentro do %TEMP%, ele não pode se apagar."""
    meipass = getattr(sys, "_MEIPASS", None)
    if not meipass:
        return set()
    pastas = (meipass, os.path.dirname(sys.executable))
    return {os.path.normcase(os.path.realpath(p)) for p in pastas}


def _recente(info: os.stat_result, idade_minima: int) -> bool:
    if not idade_minima:
        return False
    # A data de criação conta: arquivos extraídos mantêm a modificação antiga.
    criado = getattr(info, "st_birthtime", info.st_ctime)
    return time.time() - max(info.st_mtime, criado) < idade_minima


def _varrer(
    pasta: Path, alvo: Alvo, res: Resultado, protegidas: set[str], raiz: bool = True
) -> Iterator[tuple[str, os.stat_result, bool]]:
    """Gera (caminho, info, é_pasta), com o conteúdo sempre antes da pasta.

    Links e junções nunca são seguidos nem apagados.
    """
    try:
        with os.scandir(pasta) as it:
            entradas = list(it)
    except FileNotFoundError:
        return
    except OSError:
        if raiz:
            res.sem_acesso = True
        return

    for ent in entradas:
        try:
            if ent.is_symlink() or ent.is_junction():
                continue
            info = ent.stat(follow_symlinks=False)
            eh_pasta = ent.is_dir(follow_symlinks=False)
        except OSError:
            continue
        if eh_pasta:
            if not alvo.recursivo:
                continue
            if protegidas and os.path.normcase(os.path.realpath(ent.path)) in protegidas:
                continue
            yield from _varrer(Path(ent.path), alvo, res, protegidas, raiz=False)
            # Com um padrão, as pastas são do Windows: só os arquivos saem.
            if alvo.padrao == "*" and not _recente(info, alvo.idade_minima):
                yield ent.path, info, True
        elif Path(ent.name).match(alvo.padrao) and not _recente(
            info, alvo.idade_minima
        ):
            yield ent.path, info, False


def _apagar_arquivo(caminho: str, info: os.stat_result) -> bool:
    try:
        os.unlink(caminho)
        return True
    except FileNotFoundError:
        return False
    except OSError:
        if not info.st_file_attributes & stat.FILE_ATTRIBUTE_READONLY:
            return False
    try:
        os.chmod(caminho, stat.S_IWRITE)
        os.unlink(caminho)
        return True
    except OSError:
        return False


def partes_instaladas(cat: Categoria) -> list[Parte]:
    return [p for p in cat.partes if any(a.pasta.is_dir() for a in p.alvos())]


def _alvos_das_partes(
    cat: Categoria, fora: frozenset[str], res: Resultado
) -> list[Alvo]:
    """Alvos liberados; o que não pode ser limpo agora vai para `res`."""
    processos = _processos_abertos()
    admin = is_admin()
    alvos: list[Alvo] = []
    for parte in cat.partes:
        if parte.id in fora:
            continue
        existentes = [a for a in parte.alvos() if a.pasta.is_dir()]
        if not existentes:
            continue
        if parte.precisa_admin and not admin:
            res.notas.append(f"{parte.nome} só com administrador")
        elif parte.id == "update" and _atualizacao_pendente():
            res.notas.append("Windows Update espera o PC reiniciar")
        # Mexer no cache com o programa aberto pode corrompê-lo.
        elif parte.exes and (processos is None or processos & set(parte.exes)):
            if parte.id == "update":
                res.notas.append("O Windows está instalando uma atualização")
            else:
                res.abertos.append(parte.nome)
        else:
            alvos.extend(existentes)
    if res.abertos:
        res.avisos.append("Feche para limpar: " + ", ".join(res.abertos))
    return alvos


def _processar(
    cat: Categoria,
    apagar: bool,
    cancelar: threading.Event | None,
    progresso: Callable[[int], None] | None,
    fora: frozenset[str] = frozenset(),
) -> Resultado:
    """Analisa ou limpa pelas mesmas regras, para a estimativa ser fiel."""
    if cat.id == "lixeira":
        return _processar_lixeira(apagar)

    res = Resultado()
    alvos = _alvos_das_partes(cat, fora, res) if cat.partes else cat.alvos()

    protegidas = _pastas_protegidas()
    for alvo in alvos:
        if not _alvo_seguro(alvo):
            res.avisos.append(f"Pasta recusada por segurança: {alvo.pasta}")
            continue
        for caminho, info, eh_pasta in _varrer(alvo.pasta, alvo, res, protegidas):
            if cancelar is not None and cancelar.is_set():
                return res
            if eh_pasta:
                if apagar:
                    try:
                        os.rmdir(caminho)  # só funciona se ficou vazia
                    except OSError:
                        pass
                continue
            if not apagar or _apagar_arquivo(caminho, info):
                res.bytes += info.st_size
                res.arquivos += 1
            else:
                res.ignorados += 1
            if progresso is not None:
                progresso(info.st_size if apagar else 0)
    return res


def analisar(
    cat: Categoria,
    cancelar: threading.Event | None = None,
    fora: frozenset[str] = frozenset(),
) -> Resultado:
    """Mede quanto a categoria ocupa. Não apaga nada. `fora` são ids de partes."""
    return _processar(cat, False, cancelar, None, fora)


def limpar(
    cat: Categoria,
    cancelar: threading.Event | None = None,
    progresso: Callable[[int], None] | None = None,
    fora: frozenset[str] = frozenset(),
) -> Resultado:
    """Apaga a categoria. `progresso` recebe os bytes de cada arquivo tentado."""
    return _processar(cat, True, cancelar, progresso, fora)


# --------------------------------------------------------------------------
# Lixeira
# --------------------------------------------------------------------------


class _SHQUERYRBINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("i64Size", ctypes.c_longlong),
        ("i64NumItems", ctypes.c_longlong),
    ]


def _consultar_lixeira() -> tuple[int, int] | None:
    info = _SHQUERYRBINFO()
    info.cbSize = ctypes.sizeof(info)
    if ctypes.windll.shell32.SHQueryRecycleBinW(None, ctypes.byref(info)) != 0:
        return None
    return info.i64Size, info.i64NumItems


def _processar_lixeira(apagar: bool) -> Resultado:
    antes = _consultar_lixeira()
    if antes is None:
        return Resultado(avisos=["Não foi possível consultar a Lixeira"])
    if not apagar or antes[1] == 0:
        return Resultado(bytes=antes[0], arquivos=antes[1])

    codigo = ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, SHERB_SILENCIOSO)
    depois = _consultar_lixeira() or antes
    res = Resultado(
        bytes=max(0, antes[0] - depois[0]),
        arquivos=max(0, antes[1] - depois[1]),
        ignorados=depois[1],
    )
    if codigo != 0:
        res.avisos.append(f"A Lixeira retornou o código {codigo & 0xFFFFFFFF:#010x}")
    return res


# --------------------------------------------------------------------------
# Discos
# --------------------------------------------------------------------------

DISCO_REMOVIVEL, DISCO_FIXO = 2, 3
SEM_AVISO_DE_DISCO_VAZIO = 0x1


@dataclass(frozen=True)
class Disco:
    letra: str
    nome: str
    total: int
    livre: int

    @property
    def ocupado(self) -> int:
        return self.total - self.livre


def listar_discos() -> list[Disco]:
    """Discos internos e USB com mídia. Unidades de rede ficam de fora."""
    k32 = ctypes.windll.kernel32
    anterior = wintypes.DWORD()
    # Sem isto, um leitor de cartão vazio abriria um aviso do Windows.
    k32.SetThreadErrorMode(SEM_AVISO_DE_DISCO_VAZIO, ctypes.byref(anterior))
    discos = []
    try:
        mascara = k32.GetLogicalDrives()
        for i in range(26):
            if not mascara >> i & 1:
                continue
            letra = f"{chr(65 + i)}:"
            raiz = letra + "\\"
            tipo = k32.GetDriveTypeW(raiz)
            if tipo not in (DISCO_REMOVIVEL, DISCO_FIXO):
                continue
            try:
                uso = shutil.disk_usage(raiz)
            except OSError:
                continue
            if not uso.total:
                continue
            nome = ctypes.create_unicode_buffer(261)
            k32.GetVolumeInformationW(raiz, nome, 261, None, None, None, None, 0)
            padrao = "Disco local" if tipo == DISCO_FIXO else "Disco removível"
            discos.append(Disco(letra, nome.value or padrao, uso.total, uso.free))
    finally:
        k32.SetThreadErrorMode(anterior.value, None)
    return discos


# --------------------------------------------------------------------------
# Administrador, preferências e histórico
# --------------------------------------------------------------------------


def altura_livre() -> int:
    """Altura da tela sem a barra de tarefas, já descontado o zoom do Windows."""
    area = wintypes.RECT()
    user32 = ctypes.windll.user32
    if not user32.SystemParametersInfoW(0x30, 0, ctypes.byref(area), 0):
        return 10_000  # sem a medida, fica o tamanho padrão
    return int((area.bottom - area.top) * 96 / (user32.GetDpiForSystem() or 96))


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except (AttributeError, OSError):
        return False


def reabrir_como_admin() -> bool:
    """Abre outra cópia elevada. Retorna False se o usuário recusar o aviso."""
    if getattr(sys, "frozen", False):
        # Faz o .exe novo se extrair de novo, sem depender da pasta deste.
        os.environ["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
        parametros = ""
    else:
        script = Path(__file__).resolve().with_name("interface.py")
        parametros = subprocess.list2cmdline([str(script)])
    executar = ctypes.windll.shell32.ShellExecuteW
    executar.restype = ctypes.c_ssize_t
    return executar(None, "runas", sys.executable, parametros, None, 1) > 32


def _ler_json(arquivo: Path) -> dict:
    try:
        dados = json.loads(arquivo.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return dados if isinstance(dados, dict) else {}


def _gravar_json(arquivo: Path, dados: dict) -> None:
    try:
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        arquivo.write_text(json.dumps(dados), encoding="utf-8")
    except OSError:
        pass  # preferência perdida não deve impedir a limpeza


def ler_tema() -> str:
    return str(_ler_json(ARQUIVO_CONFIG).get("tema", ""))


def salvar_tema(tema: str) -> None:
    _gravar_json(ARQUIVO_CONFIG, _ler_json(ARQUIVO_CONFIG) | {"tema": tema})


def total_historico() -> int:
    total = _ler_json(ARQUIVO_HISTORICO).get("total_bytes", 0)
    return max(0, total) if isinstance(total, int) else 0


def ler_registros() -> list[dict]:
    """Limpezas anteriores, da mais nova para a mais antiga."""
    lista = _ler_json(ARQUIVO_HISTORICO).get("registros", [])
    if not isinstance(lista, list):
        return []
    validos = [
        r
        for r in lista
        if isinstance(r, dict)
        and isinstance(r.get("quando"), (int, float))
        and isinstance(r.get("bytes"), int)
    ]
    return validos[::-1]


def somar_historico(bytes_liberados: int, agendada: bool = False) -> int:
    total = total_historico()
    if bytes_liberados <= 0:
        return total
    total += bytes_liberados
    novo = {"quando": time.time(), "bytes": bytes_liberados, "agendada": agendada}
    registros = [*ler_registros()[::-1], novo][-MAXIMO_REGISTROS:]
    _gravar_json(ARQUIVO_HISTORICO, {"total_bytes": total, "registros": registros})
    return total


def ler_partes_fora() -> dict[str, frozenset[str]]:
    """Partes que o usuário desmarcou, por categoria."""
    dados = _ler_json(ARQUIVO_CONFIG).get("partes_fora", {})
    if not isinstance(dados, dict):
        return {}
    return {k: frozenset(map(str, v)) for k, v in dados.items() if isinstance(v, list)}


def salvar_partes_fora(partes: dict[str, frozenset[str]]) -> None:
    dados = {k: sorted(v) for k, v in partes.items() if v}
    _gravar_json(ARQUIVO_CONFIG, _ler_json(ARQUIVO_CONFIG) | {"partes_fora": dados})


def formatar_tamanho(n: float) -> str:
    for unidade, casas in (("B", 0), ("KB", 0), ("MB", 1)):
        if n < 1024:
            return f"{n:.{casas}f} {unidade}".replace(".", ",")
        n /= 1024
    unidade = "GB"
    if n >= 1000:  # como 1863 GB fica melhor em TB
        n, unidade = n / 1024, "TB"
    return f"{n:.2f} {unidade}".replace(".", ",")
