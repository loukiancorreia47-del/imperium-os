@echo off
chcp 65001 >nul
title IMPERIUM OS V10 - Version finale - Installation
cd /d "%~dp0"
echo.
echo   ============================================================
echo     IMPERIUM OS V10 - Version finale - Ordinateur Imperial 7874
echo     Verification de l'installation
echo   ============================================================
echo.

rem --- 1. Python present ?
set PY=
where python >nul 2>nul && set PY=python
if not defined PY (
    where py >nul 2>nul && set PY=py
)
if not defined PY (
    echo   [X] Python introuvable sur ce PC.
    echo.
    echo   Installez Python 3.11 ou plus recent depuis https://www.python.org
    echo   IMPORTANT : cochez "Add python.exe to PATH" pendant l'installation.
    echo   Puis relancez INSTALLER.bat.
    echo.
    pause
    exit /b 1
)
for /f "tokens=*" %%v in ('%PY% --version 2^>^&1') do echo   [OK] %%v detecte ^(commande : %PY%^)

rem --- 2. Version suffisante ? (3.10 minimum)
%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)"
if errorlevel 1 (
    echo   [X] Python trop ancien : 3.10 minimum requis.
    pause
    exit /b 1
)
echo   [OK] Version de Python suffisante.

rem --- 3. Fichiers du projet presents ?
if not exist "src\imperium_os\__main__.py" (
    echo   [X] Dossier src\imperium_os introuvable.
    echo   Decompressez le ZIP complet, puis lancez INSTALLER.bat
    echo   depuis le dossier imperium-os, a cote du dossier src.
    pause
    exit /b 1
)
echo   [OK] Fichiers IMPERIUM OS presents.

rem --- 4. Dossier de donnees
if not exist "data" mkdir "data"
echo   [OK] Dossier data pret ^(votre base y vivra, en local^).

rem --- 5. Test de demarrage a blanc (base temporaire)
set PYTHONPATH=src
%PY% -c "from imperium_os import __version__; from imperium_os.db import Database; from imperium_os.empire100 import V100Service; from imperium_os.empire101 import V101Service, FEATURES; d=Database(':memory:'); V100Service(d); V101Service(d); print('  [OK] IMPERIUM OS v' + __version__ + ' Edition souveraine, schema v' + str(d.schema_version()) + ', ' + str(len(FEATURES)) + ' nouveautes')"
if errorlevel 1 (
    echo   [X] Le test interne a echoue. Notez le message ci-dessus.
    pause
    exit /b 1
)

rem --- 6. Raccourci bureau (optionnel, sans ecraser)
set SHORTCUT=%USERPROFILE%\Desktop\IMPERIUM OS.lnk
if not exist "%SHORTCUT%" (
    powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut('%SHORTCUT%'); $s.TargetPath='%~dp0DEMARRER_IMPERIUM_OS.bat'; $s.WorkingDirectory='%~dp0'; $s.Description='IMPERIUM OS - Ordinateur Imperial 7874'; $s.Save()" >nul 2>nul
    if exist "%SHORTCUT%" echo   [OK] Raccourci cree sur le bureau.
)

echo.
echo   ============================================================
echo     Installation terminee, Votre Majeste.
echo     Lancez DEMARRER_IMPERIUM_OS.bat (ou le raccourci bureau).
echo     Premier lancement : creez votre compte EMPEREUR.
echo     Aucune dependance a installer : Python suffit.
echo   ============================================================
echo.
pause
