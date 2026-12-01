@echo off
setlocal
cd /d "%~dp0"

py -m pip show PyMuPDF Pillow sv-ttk pyHanko >nul 2>&1
if errorlevel 1 (
    echo Mancano una o piu' dipendenze. Installazione in corso...
    py -m pip install -r requirements.txt
    if errorlevel 1 (
        echo.
        echo Installazione non riuscita. Controlla che Python e pip siano installati
        echo e che il computer possa raggiungere il repository dei pacchetti.
        pause
        exit /b 1
    )
)

py app.py
if errorlevel 1 pause
