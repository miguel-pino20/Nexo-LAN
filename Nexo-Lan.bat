@echo off
cd /d "%~dp0"
where py >nul 2>&1
if errorlevel 1 goto python
py -3 -B nexo.py
goto fin
:python
python -B nexo.py
:fin
if errorlevel 1 pause
