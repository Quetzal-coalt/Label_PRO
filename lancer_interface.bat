@echo off
title LabelPro — Interface
cd /d "%~dp0"
py ui.py
if %errorlevel% neq 0 (
    echo.
    echo  Erreur au lancement. Verifiez que Python est installe.
    pause
)
