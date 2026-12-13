@echo off
setlocal
cd /d "%~dp0"
if not exist "%~dp0Instalar-Adaptador-Nexo.ps1" goto error_adaptador
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Instalar-Adaptador-Nexo.ps1" -Comprobar
if errorlevel 3 goto error_adaptador
if errorlevel 2 goto ofrecer_adaptador
if errorlevel 1 goto error_adaptador
goto lanzar

:ofrecer_adaptador
echo Falta el adaptador de juegos de Nexo-LAN. La instalacion requiere permiso de administrador.
choice /C SN /N /M "Instalar Nexo-LAN Juegos ahora? [S/N] "
if errorlevel 2 goto lanzar
if not errorlevel 1 goto lanzar
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Instalar-Adaptador-Nexo.ps1"
if errorlevel 1 goto error_adaptador
goto lanzar

:error_adaptador
echo No se pudo comprobar o instalar el adaptador. Nexo-LAN se abrira de todos modos.

:lanzar
where py >nul 2>&1
if errorlevel 1 goto python
py -3 -B nexo.py
goto fin
:python
python -B nexo.py
:fin
if errorlevel 1 pause
