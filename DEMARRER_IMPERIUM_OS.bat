@echo off
title IMPERIUM OS - Ordinateur Imperial 7874
cd /d "%~dp0"
set PYTHONPATH=src
echo.
echo   Ordinateur Imperial 7874 en ligne.
echo   Ouverture de http://127.0.0.1:8787/ dans quelques secondes.
echo   Laissez cette fenetre ouverte pendant l'utilisation.
echo   Fermez-la pour arreter IMPERIUM OS.
echo.
start "" /min cmd /c "timeout /t 2 /nobreak >nul & start http://127.0.0.1:8787/"
where python >nul 2>nul
if %errorlevel%==0 (
    python -m imperium_os
) else (
    py -m imperium_os
)
echo.
echo   IMPERIUM OS est arrete.
pause
