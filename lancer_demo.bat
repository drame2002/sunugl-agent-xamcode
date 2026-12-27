@echo off
chcp 65001 >nul
cd /d "%~dp0"
title SUNUGL AI - XamCode-GL (ISI Dieuppeul)
echo ======================================================================
echo   SUNUGL AI - Plateforme Genie Logiciel (Equipe XamCode-GL)
echo ======================================================================

if not exist "web_app.py" (
    echo.
    echo [!] ERREUR : Vous avez ouvert lancer_demo.bat depuis l'interieur du ZIP !
    echo Faites Clic droit sur le fichier ZIP puis "Extraire tout..." avant de lancer.
    echo.
    pause
    exit /b 1
)

if exist "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" (
    set "PY_CMD=%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
    goto :FOUND_PY
)

where py >nul 2>nul
if not errorlevel 1 (
    set "PY_CMD=py"
    goto :FOUND_PY
)

where python >nul 2>nul
if not errorlevel 1 (
    set "PY_CMD=python"
    goto :FOUND_PY
)

echo.
echo [!] Python 3 n'est pas encore installe sur cet ordinateur.
echo 1. Installez Python depuis : https://www.python.org/downloads/
echo 2. IMPORTANT : Cochez la case "Add python.exe to PATH" en bas !
echo 3. Relancez ensuite lancer_demo.bat.
echo.
pause
exit /b 1

:FOUND_PY
echo Verification de la bibliotheque google-genai...
"%PY_CMD%" -c "import google.genai" >nul 2>nul
if errorlevel 1 (
    echo Installation automatique de google-genai...
    "%PY_CMD%" -m pip install -U google-genai
)

echo Demarrage de SUNUGL AI dans votre navigateur...
"%PY_CMD%" web_app.py
pause
