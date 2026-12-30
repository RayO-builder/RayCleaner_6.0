# -*- mode: python ; coding: utf-8 -*-
from flet_desktop import ensure_client_cached
from PyInstaller.utils.hooks import collect_all
from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo,
    StringFileInfo,
    StringStruct,
    StringTable,
    VarFileInfo,
    VarStruct,
    VSVersionInfo,
)

VERSAO = (6, 0, 3, 0)
texto_versao = '.'.join(map(str, VERSAO[:3]))

# Aparece em Propriedades > Detalhes. Sem isso o .exe fica anônimo.
versao = VSVersionInfo(
    ffi=FixedFileInfo(filevers=VERSAO, prodvers=VERSAO),
    kids=[
        StringFileInfo([
            StringTable('041604B0', [
                StringStruct('CompanyName', 'RayO-builder'),
                StringStruct('FileDescription', 'RayCleaner - limpeza e otimização do PC'),
                StringStruct('FileVersion', texto_versao),
                StringStruct('InternalName', 'RayCleaner6'),
                StringStruct('OriginalFilename', 'RayCleaner6.exe'),
                StringStruct('ProductName', 'RayCleaner'),
                StringStruct('ProductVersion', texto_versao),
            ])
        ]),
        VarFileInfo([VarStruct('Translation', [0x0416, 1200])]),
    ],
)

datas = [('logo.png', '.'), ('icone.ico', '.')]
binaries = []
hiddenimports = []
tmp_ret = collect_all('flet')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]


a = Analysis(
    ['interface.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='RayCleaner6',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['icone.ico'],
    version=versao,
)

# A janela do Flet vai junto. Sem ela, o app baixaria o flet.exe da internet
# na primeira abertura, o que falha em alguns PCs e parece coisa de vírus.
janela = Tree(str(ensure_client_cached() / 'flet'), prefix='janela')

# Pasta pronta, em vez de um .exe que se descompacta no %TEMP% ao abrir.
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    janela,
    strip=False,
    upx=False,
    name='RayCleaner6',
)
