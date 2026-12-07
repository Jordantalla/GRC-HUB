@echo off
rem ======================================================================
rem  GRC-HUB : demarrage en local, en un double-clic.
rem  - si l'application tourne deja : ouvre simplement le navigateur ;
rem  - sinon : demarre le serveur, puis ouvre le navigateur des qu'il repond.
rem  Pour arreter : fermer cette fenetre (ou Ctrl+C).
rem  Le serveur n'ecoute que sur 127.0.0.1 : il n'est pas accessible depuis le reseau.
rem ======================================================================
chcp 65001 >nul
title GRC-HUB - serveur local (fermer cette fenetre pour arreter)
cd /d "%~dp0"

set "URL=http://127.0.0.1:8000/"

if not exist ".venv\Scripts\python.exe" (
    echo [ERREUR] Environnement Python introuvable dans "%CD%\.venv".
    echo Suivez l'installation du README, puis relancez ce fichier.
    pause
    exit /b 1
)
if not exist ".env" (
    echo [ERREUR] Fichier de configuration ".env" introuvable dans "%CD%".
    pause
    exit /b 1
)

rem Deja demarre ? On ouvre seulement le navigateur.
powershell -NoProfile -Command "try { $c = New-Object Net.Sockets.TcpClient('127.0.0.1', 8000); $c.Close(); exit 0 } catch { exit 1 }"
if %errorlevel%==0 (
    echo GRC-HUB est deja demarre : ouverture du navigateur.
    start "" "%URL%"
    exit /b 0
)

rem Met la base a jour apres une nouvelle version du code (migrations : ajouts de colonnes
rem ou de tables, sans effacer de donnees). Rien a faire si la base est deja a jour.
".venv\Scripts\python.exe" manage.py migrate --noinput
if errorlevel 1 (
    echo [ERREUR] La mise a jour de la base a echoue : le serveur n'est pas demarre.
    echo Copiez le message ci-dessus pour le diagnostic.
    pause
    exit /b 1
)

echo.
echo   GRC-HUB demarre...  Le navigateur va s'ouvrir sur %URL%
echo   Gardez cette fenetre ouverte pendant l'utilisation ; fermez-la pour arreter.
echo.

rem Ouvre le navigateur des que le serveur repond (30 secondes au plus).
start "" /b powershell -NoProfile -WindowStyle Hidden -Command "for ($i = 0; $i -lt 60; $i++) { try { $c = New-Object Net.Sockets.TcpClient('127.0.0.1', 8000); $c.Close(); Start-Process '%URL%'; break } catch { Start-Sleep -Milliseconds 500 } }"

".venv\Scripts\python.exe" manage.py runserver 127.0.0.1:8000
echo.
echo Le serveur s'est arrete.
pause
