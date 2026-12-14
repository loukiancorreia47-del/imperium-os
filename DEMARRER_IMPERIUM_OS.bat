@echo off
chcp 65001 >nul
title IMPERIUM OS V10 - Version finale - Ordinateur Imperial 7874
cd /d "%~dp0"
set PYTHONPATH=src
echo.
echo   Ordinateur Imperial 7874 en ligne - version finale V10.
echo   Centre final : http://127.0.0.1:8787/v10
echo   Ouverture de http://127.0.0.1:8787/ des que le serveur repond.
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
start "" /min powershell -NoProfile -Command "for($i=0;$i -lt 50;$i++){try{Invoke-WebRequest -UseBasicParsing -TimeoutSec 1 http://127.0.0.1:8787/ | Out-Null; break}catch{Start-Sleep -Milliseconds 200}}; Start-Process http://127.0.0.1:8787/"
%PY% -m imperium_os
echo.
echo   IMPERIUM OS est arrete. Les archives sont en securite.
pause
