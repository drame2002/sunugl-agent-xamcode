@echo off
chcp 65001 >nul
cd /d "%~dp0"
title SUNUGL AI - Partage Wi-Fi Equipe XamCode-GL
echo ======================================================================
echo   PARTAGE WI-FI LOCAL - EQUIPE XAMCODE-GL (Meme Wi-Fi ou Hotspot)
echo ======================================================================

if exist "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" (
    set "PY_CMD=%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
    goto :RUN_WIFI
)

where py >nul 2>nul
if not errorlevel 1 (
    set "PY_CMD=py"
    goto :RUN_WIFI
)

set "PY_CMD=python"

:RUN_WIFI
echo.
echo Lien Wi-Fi que les autres membres peuvent taper dans leur navigateur :
"%PY_CMD%" -c "import socket; ips = {i[4][0] for i in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET) if not i[4][0].startswith('127.')}; [print(f'  ->  http://{ip}:8080') for ip in sorted(ips)]"
echo.
"%PY_CMD%" web_app.py --host 0.0.0.0
pause
