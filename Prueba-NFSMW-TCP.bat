@echo off
setlocal
set "NEXO_CFG_ORIGINAL=1"
set "NEXO_RELEVO_TCP=1"
echo Registro en %USERPROFILE%\Nexo-9900.txt
call "%~dp0Nexo-Lan.bat"
endlocal
