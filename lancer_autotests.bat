@echo off
chcp 65001 >nul
title SunuDebug AI - Auto-Tests Qualite Agent (XamCode-GL)
echo ===============================================================
echo   AUTO-TESTS UNITAIRES DU MOTEUR SUNUDEBUG AI (XamCode-GL)
echo ===============================================================

where py >nul 2>nul
if %ERRORLEVEL% EQU 0 (
    py -m unittest discover -s tests -v
) else (
    python -m unittest discover -s tests -v
)
pause
