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
from typing import Callable, Iterator

# Arquivos temporários mais novos que isto são poupados: podem pertencer a
# uma instalação ou programa em andamento.
IDADE_MINIMA_TEMP = 24 * 60 * 60

SHERB_SILENCIOSO = 0x1 | 0x2 | 0x4  # sem confirmação, sem progresso, sem som

LOCAL = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local"))
ROAMING = Path(os.environ.get("APPDATA", Path.home() / "AppData/Roaming"))
WINDOWS = Path(os.environ.get("SystemRoot", r"C:\Windows"))
PROGRAMDATA = Path(os.environ.get("ProgramData", r"C:\ProgramData"))
ARQUIVO_HISTORICO = LOCAL / "RayCleaner" / "historico.json"
ARQUIVO_CONFIG = LOCAL / "RayCleaner" / "config.json"


@dataclass(frozen=True)
class Alvo:
    """Uma pasta a limpar. A própria pasta nunca é apagada, só o conteúdo."""

    pasta: Path
    padrao: str = "*"
    recursivo: bool = True
    idade_minima: int = 0


@dataclass(frozen=True)
class Categoria:
    id: str
    nome: str
    descricao: str
    alvos: Callable[[], list[Alvo]]
    marcada: bool = False
    precisa_admin: bool = False


@dataclass
class Resultado:
    bytes: int = 0
    arquivos: int = 0
    ignorados: int = 0
    sem_acesso: bool = False
    avisos: list[str] = field(default_factory=list)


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


def _processos_abertos() -> set[str] | None:
    """Nomes dos processos em execução, ou None se não foi possível listar."""
    try:
        saida = subprocess.run(
            ["tasklist", "/FO", "CSV", "/NH"],
            capture_output=True,
            text=True,
            errors="replace",
            timeout=15,
            check=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    return {linha.split('","')[0].strip('"').lower() for linha in saida.splitlines()}


def _navegadores() -> tuple[list[Alvo], list[str]]:
    """Caches dos navegadores fechados e a lista dos que estão abertos."""
    processos = _processos_abertos()
    alvos: list[Alvo] = []
    abertos: list[str] = []

    encontrados: list[tuple[str, str, list[Path]]] = []
    for nome, (exe, base) in NAVEGADORES_CHROMIUM.items():
        pastas = [p for c in PASTAS_CACHE for p in base.glob(f"*/{c}")]
        encontrados.append((nome, exe, pastas))
    encontrados.append(
        ("Firefox", "firefox.exe", list(PERFIS_FIREFOX.glob("*/cache2")))
    )

    for nome, exe, pastas in encontrados:
        if not pastas:
            continue
        # Mexer no cache com o navegador aberto pode corrompê-lo.
        if processos is None or exe in processos:
            abertos.append(nome)
        else:
            alvos.extend(Alvo(p) for p in pastas)
    return alvos, abertos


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
        "navegadores",
        "Cache dos navegadores",
        "Não apaga senhas, histórico nem logins",
        lambda: _navegadores()[0],
    ),
    Categoria(
        "miniaturas",
        "Miniaturas",
        "O Windows recria quando precisar",
        lambda: [
            Alvo(LOCAL / "Microsoft/Windows/Explorer", "thumbcache_*.db", False)
        ],
    ),
    Categoria(
        "recentes",
        "Itens recentes",
        "Só os atalhos; itens fixados ficam",
        lambda: [Alvo(ROAMING / "Microsoft/Windows/Recent", "*.lnk", False)],
    ),
    Categoria(
        "prefetch",
        "Prefetch",
        "Pode deixar a próxima abertura mais lenta",
        lambda: [Alvo(WINDOWS / "Prefetch", "*.pf", False)],
        precisa_admin=True,
    ),
    Categoria(
        "lixeira",
        "Lixeira",
        "Apaga de vez, sem recuperação",
        lambda: [],
    ),
]


# --------------------------------------------------------------------------
# Varredura e remoção
# --------------------------------------------------------------------------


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
    """O .exe do PyInstaller roda de dentro do %TEMP%; não pode se apagar."""
    meipass = getattr(sys, "_MEIPASS", None)
    return {os.path.normcase(os.path.realpath(meipass))} if meipass else set()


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
            if not _recente(info, alvo.idade_minima):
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


def _processar(
    cat: Categoria,
    apagar: bool,
    cancelar: threading.Event | None,
    progresso: Callable[[int], None] | None,
) -> Resultado:
    """Analisa ou limpa pelas mesmas regras, para a estimativa ser fiel."""
    if cat.id == "lixeira":
        return _processar_lixeira(apagar)

    res = Resultado()
    if cat.id == "navegadores":
        alvos, abertos = _navegadores()
        if abertos:
            res.avisos.append("Feche para limpar: " + ", ".join(abertos))
    else:
        alvos = cat.alvos()

    protegidas = _pastas_protegidas()
    for alvo in alvos:
        if not _pasta_segura(alvo.pasta):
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


def analisar(cat: Categoria, cancelar: threading.Event | None = None) -> Resultado:
    """Mede quanto a categoria ocupa. Não apaga nada."""
    return _processar(cat, False, cancelar, None)


def limpar(
    cat: Categoria,
    cancelar: threading.Event | None = None,
    progresso: Callable[[int], None] | None = None,
) -> Resultado:
    """Apaga a categoria. `progresso` recebe os bytes de cada arquivo tentado."""
    return _processar(cat, True, cancelar, progresso)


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


def somar_historico(bytes_liberados: int) -> int:
    total = total_historico() + bytes_liberados
    _gravar_json(ARQUIVO_HISTORICO, {"total_bytes": total})
    return total


def formatar_tamanho(n: float) -> str:
    for unidade, casas in (("B", 0), ("KB", 0), ("MB", 1)):
        if n < 1024:
            return f"{n:.{casas}f} {unidade}".replace(".", ",")
        n /= 1024
    unidade = "GB"
    if n >= 1000:  # como 1863 GB fica melhor em TB
        n, unidade = n / 1024, "TB"
    return f"{n:.2f} {unidade}".replace(".", ",")
