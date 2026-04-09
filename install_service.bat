@echo off
title LabelPro — Installation Service Windows
cd /d "%~dp0"
echo.
echo  ============================================
echo    LabelPro — Installation Service Windows
echo  ============================================
echo.

:: Vérifier droits admin
net session >nul 2>&1
if %errorlevel% neq 0 (
    echo  [ERREUR] Ce script doit etre execute en tant qu'Administrateur.
    echo  Clic droit sur install_service.bat ^> Executer en tant qu'administrateur
    pause
    exit /b 1
)

:: Installer les dépendances Python
echo  [1/3] Installation des dependances Python...
py -m pip install reportlab watchdog pywin32 --quiet
if %errorlevel% neq 0 (
    echo  [WARN] pip a rencontre une erreur, mais on continue...
)

:: Finaliser pywin32
echo  [2/3] Finalisation pywin32...
py -c "import win32serviceutil" 2>nul
if %errorlevel% neq 0 (
    for /f "tokens=*" %%i in ('py -c "import sys; print(sys.prefix)"') do set PYDIR=%%i
    if exist "%PYDIR%\Scripts\pywin32_postinstall.py" (
        py "%PYDIR%\Scripts\pywin32_postinstall.py" -install >nul 2>&1
    )
)

:: Installer le service
echo  [3/3] Installation du service Windows...
py windows_service.py install
if %errorlevel% neq 0 (
    echo  [WARN] Installation via pywin32 echouee, tentative via sc.exe...
    py windows_service.py install
)

echo.
echo  ============================================
echo    Installation terminee !
echo  ============================================
echo.
echo  Commandes utiles :
echo    Demarrer  : py windows_service.py start
echo    Arreter   : py windows_service.py stop
echo    Desinstaller : py windows_service.py remove
echo    Interface : double-cliquer sur lancer_interface.bat
echo.
echo  Le service demarrera automatiquement avec Windows.
echo.
pause
