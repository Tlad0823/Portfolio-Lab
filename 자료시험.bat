@echo off
cd /d "%~dp0"
call setup.cmd
if errorlevel 1 goto end
"%PY%" check_data.py
:end
pause
