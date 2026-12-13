@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Instalar-Adaptador-Nexo.ps1"
if errorlevel 1 (
    echo No se pudo instalar el adaptador de Nexo-LAN.
    pause
    exit /b 1
)
echo Adaptador de Nexo-LAN listo.
pause
