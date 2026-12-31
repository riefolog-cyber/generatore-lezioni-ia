@echo off
chcp 65001 >nul
set PYTHONUTF8=1
title Generatore lezioni - Pannello di controllo
cd /d "%~dp0"
if not exist "src\panel.py" (
  echo ERRORE: AVVIA.bat deve restare nella cartella del progetto, accanto a src\ e config\.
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

rem .venv e' usabile solo se il suo python parte davvero: un venv che punta a
rem un interprete rimosso (es. Python aggiornato/disinstallato) si ricrea.
set "VENV_OK="
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -c "import sys" >nul 2>&1
  if not errorlevel 1 set "VENV_OK=1"
)
if not defined VENV_OK (
  if exist ".venv\Scripts\python.exe" (
    echo Ambiente virtuale .venv non valido: lo ricreo...
  ) else (
    echo Creo ambiente virtuale .venv una tantum...
  )
  %SYS_PY% -m venv --clear .venv
  if errorlevel 1 (
    echo ERRORE: creazione di .venv fallita.
    pause >nul
    exit /b 1
  )
  call .venv\Scripts\activate.bat
  python -m pip install --upgrade pip
  python -m pip install -r config/requirements.txt -r config/requirements-extra.txt
) else (
  call .venv\Scripts\activate.bat
)
if /i "%~1"=="gui" (
  python src/app.py
) else (
  python src/panel.py
)
echo.
echo Finito. Premi un tasto per chiudere.
pause >nul

