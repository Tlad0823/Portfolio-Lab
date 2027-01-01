@echo off
rem Prepares the Python environment. Called by the two launchers.
chcp 65001 >nul
set PYTHONUTF8=1
set "VENV=%LOCALAPPDATA%\portfolio-lab-env"
set "PY=%VENV%\Scripts\python.exe"
if not exist "%PY%" (
  py -3 -m venv "%VENV%" 2>nul || python -m venv "%VENV%" 2>nul
)
if not exist "%PY%" (
  echo Python 3.11 or newer is required: https://www.python.org/downloads/
  echo Check "Add python.exe to PATH" when you install it, then run this file again.
  exit /b 1
)
"%PY%" -c "import sys; sys.exit(sys.version_info < (3, 11))" || (
  echo Python 3.11 or newer is required. Install it, delete the folder below, and run this file again.
  echo %VENV%
  exit /b 1
)
fc /b "%~dp0requirements.txt" "%VENV%\installed.txt" >nul 2>nul && exit /b 0
echo Installing required tools. This happens only once and takes a few minutes...
"%PY%" -m pip install --disable-pip-version-check -q -r "%~dp0requirements.txt" || (
  echo Installation failed. Check the internet connection and run this file again.
  exit /b 1
)
copy /y "%~dp0requirements.txt" "%VENV%\installed.txt" >nul
exit /b 0
