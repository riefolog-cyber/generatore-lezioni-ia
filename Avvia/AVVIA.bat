@echo off
chcp 65001 >nul
rem Launcher: richiama il programma nella cartella radice del repository.
call "%~dp0..\AVVIA.bat" %*
exit /b %ERRORLEVEL%
