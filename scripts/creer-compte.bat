@echo off
rem ======================================================================
rem  GRC-HUB : creation d'un compte (a faire une seule fois par personne).
rem  Le mot de passe est demande par l'application, il ne s'affiche pas.
rem  Compte administrateur de la plateforme : repondre O a la derniere question.
rem ======================================================================
chcp 65001 >nul
title GRC-HUB - creation d'un compte
cd /d "%~dp0.."

if not exist ".venv\Scripts\python.exe" (
    echo [ERREUR] Environnement Python introuvable.
    pause
    exit /b 1
)

echo.
set /p "EMAIL=Adresse e-mail du compte : "
set /p "NOM=Nom complet (ex. Camille Martin) : "
set /p "ADMIN=Administrateur de la plateforme ? (O/N) : "

set "OPTION="
if /i "%ADMIN%"=="O" set "OPTION=--staff"

echo.
echo Choisissez maintenant le mot de passe (12 caracteres au moins, il ne s'affiche pas) :
".venv\Scripts\python.exe" manage.py create_account --email "%EMAIL%" --full-name "%NOM%" %OPTION%
echo.
pause
