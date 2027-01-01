@echo off
chcp 65001 >nul
set PYTHONUTF8=1
rem di default il pannello accetta anche tablet/telefono sulla stessa Wi-Fi
if not defined LEZIONI_LAN set "LEZIONI_LAN=1"
title Generatore lezioni - Pannello di controllo
cd /d "%~dp0app"
if not exist "src\panel.py" (
  echo ERRORE: AVVIA.bat deve restare nella cartella progetto, accanto alla cartella app\.
  pause >nul
  exit /b 1
)
if exist "%ProgramFiles%\nodejs\node.exe" set "PATH=%ProgramFiles%\nodejs;%PATH%"
for /d %%d in ("%LOCALAPPDATA%\Programs\*\resources\node") do if exist "%%d\node.exe" set "PATH=%%d;%PATH%"

rem Interprete di sistema per creare/riparare .venv:
rem preferisce Python 3.15 (py launcher), altrimenti il python del PATH.
set "SYS_PY="
py -3.15 --version >nul 2>&1 && set "SYS_PY=py -3.15"
if not defined SYS_PY (
  python --version >nul 2>&1
  if not errorlevel 1 set "SYS_PY=python"
)
if not defined SYS_PY (
  echo ERRORE: Python non trovato nel PATH. Installa Python 3.10+ da python.org
  echo e riavvia questo file.
  pause >nul
  exit /b 1
)

rem .venv e' nella cartella principale del progetto; e' usabile solo se il suo
rem python parte davvero: un venv che punta a un interprete rimosso si ricrea.
set "VENV=%~dp0.venv"
set "VENV_OK="
if exist "%VENV%\Scripts\python.exe" (
  "%VENV%\Scripts\python.exe" -c "import sys" >nul 2>&1
  if not errorlevel 1 set "VENV_OK=1"
)
if not defined VENV_OK (
  if exist "%VENV%\Scripts\python.exe" (
    echo Ambiente virtuale .venv non valido: lo ricreo...
  ) else (
    echo Creo ambiente virtuale .venv una tantum...
  )
  %SYS_PY% -m venv --clear "%VENV%"
  if errorlevel 1 (
    echo ERRORE: creazione di .venv fallita.
    pause >nul
    exit /b 1
  )
  call "%VENV%\Scripts\activate.bat"
  python -m pip install --upgrade pip
  rem requirements.lock fissa le versioni gia' testate (constraints)
  python -m pip install -r config/requirements.txt -r config/requirements-extra.txt -c config/requirements.lock
) else (
  call "%VENV%\Scripts\activate.bat"
)
python src/panel.py
echo.
echo Finito. Premi un tasto per chiudere.
pause >nul
