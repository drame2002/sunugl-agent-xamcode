@echo off
title Installation Sunu Agent pour VS Code (XamCode-GL)
echo ============================================================
echo   SUNU AGENT - Installation automatique dans VS Code
echo ============================================================
echo.
where code >nul 2>nul
if errorlevel 1 (
    echo [ERREUR] La commande 'code' (VS Code) n'est pas trouvee dans le PATH.
    echo Installez manuellement dans VS Code : Extensions -> ... -> Install from VSIX...
    pause
    exit /b 1
)
call code --install-extension "%~dp0SunuAgent_VSCode_1.0.0.vsix" --force
if errorlevel 1 (
    echo [ERREUR] L'installation a echoue.
    pause
    exit /b 1
)
echo.
echo [SUCCES] Sunu Agent est installe dans VS Code !
echo Redemarrez VS Code puis faites un clic droit dans votre code.
pause
