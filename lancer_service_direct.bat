@echo off
title LabelPro — Service (mode direct)
cd /d "%~dp0"
echo.
echo  LabelPro Service — mode direct (sans installation service Windows)
echo  Laissez cette fenetre ouverte. Le service tourne en arriere-plan.
echo  Pour un vrai service Windows, utilisez install_service.bat
echo.
py service_core.py
if %errorlevel% neq 0 (
    echo  Erreur. Verifiez les dependances : py -m pip install reportlab watchdog
    pause
)
