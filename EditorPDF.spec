# -*- mode: python ; coding: utf-8 -*-
# Configurazione PyInstaller: crea un unico file EditorPDF.exe con l'icona dell'app.
# Uso: py -m PyInstaller --noconfirm EditorPDF.spec   (oppure avvia Crea_exe.bat)

a = Analysis(
    ["app.py"],
    pathex=[],
    binaries=[],
    datas=[("assets/icona.ico", "assets"), ("assets/icona.png", "assets")],
    hiddenimports=["PIL._tkinter_finder"],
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
)
