@echo off
chcp 65001 >nul
title IMPERIUM OS V5 - Ordinateur Imperial 7874
cd /d "%~dp0"
set PYTHONPATH=src
echo.
echo   Ordinateur Imperial 7874 en ligne.
echo   Ouverture de http://127.0.0.1:8787/ dans quelques secondes.
echo   Laissez cette fenetre ouverte pendant l'utilisation.
echo   Fermez-la (ou Ctrl+C) pour arreter IMPERIUM OS.
echo.
set PY=
where python >nul 2>nul && set PY=python
if not defined PY (
    where py >nul 2>nul && set PY=py
)
if not defined PY (
    echo   [X] Python introuvable. Lancez d'abord INSTALLER.bat,
    echo   il vous guidera pas a pas.
    echo.
    pause
    exit /b 1
)
start "" /min cmd /c "timeout /t 2 /nobreak >nul & start http://127.0.0.1:8787/"
%PY% -m imperium_os
echo.
echo   IMPERIUM OS est arrete. Les archives sont en securite.
pause
