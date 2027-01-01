@echo off
cd /d "%~dp0"
call setup.cmd
if errorlevel 1 goto end
echo The browser will open. Close this window to stop the program.
"%PY%" -m streamlit run app.py
:end
pause
