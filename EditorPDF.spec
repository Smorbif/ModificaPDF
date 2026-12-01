# -*- mode: python ; coding: utf-8 -*-
# Configurazione PyInstaller: crea un unico file EditorPDF.exe con l'icona dell'app.
# Uso: py -m PyInstaller --noconfirm EditorPDF.spec   (oppure avvia Crea_exe.bat)

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

a = Analysis(
    ["app.py"],
    pathex=[],
    binaries=[],
    datas=[("assets/icona.ico", "assets"), ("assets/icona.png", "assets"), ("assets/fonts", "assets/fonts")]
    + collect_data_files("sv_ttk") + collect_data_files("pyhanko") + collect_data_files("pyhanko_certvalidator"),
    hiddenimports=["PIL._tkinter_finder", "sv_ttk"] + collect_submodules("pyhanko") + collect_submodules("pyhanko_certvalidator"),
    hookspath=[],
    runtime_hooks=[],
    excludes=["numpy", "matplotlib", "pandas", "scipy", "IPython", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="EditorPDF",
    debug=False,
    strip=False,
    upx=False,
    console=False,
    icon="assets/icona.ico",
    version="versione_exe.txt",
)
