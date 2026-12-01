@echo off
setlocal
cd /d "%~dp0"

echo Creazione di EditorPDF.exe in corso (richiede qualche minuto)...
echo.

py -m pip install -r requirements.txt pyinstaller
if errorlevel 1 goto errore

py -m PyInstaller --noconfirm --clean EditorPDF.spec
if errorlevel 1 goto errore

echo.
echo Fatto! Il programma e' in:  %~dp0dist\EditorPDF.exe
echo Puoi copiarlo dove vuoi (es. sul Desktop): non servono altri file.
explorer "%~dp0dist"
pause
exit /b 0

:errore
echo.
echo Creazione non riuscita: controlla i messaggi qui sopra.
pause
exit /b 1
