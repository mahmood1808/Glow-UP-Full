@echo off
setlocal
chcp 65001 >nul 2>&1
cd /d "%~dp0"
title GlowUp
if not exist "run.py" (
  echo [GlowUp] Extract the ZIP file first, then run run.bat from the extracted folder.
  pause
  exit /b 1
)
set "PY="
py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)" >nul 2>&1 && set "PY=py -3"
if not defined PY python -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)" >nul 2>&1 && set "PY=python"
if not defined PY (
  echo [GlowUp] PROBLEM: Python 3.10 or newer was not found.
  echo [GlowUp] WHAT TO DO: Install Python 3.12 from https://www.python.org/downloads/
  echo            and tick "Add python.exe to PATH" during setup. Then double-click run.bat again.
  pause
  exit /b 1
)
%PY% run.py %*
if errorlevel 1 (
  echo.
  echo [GlowUp] The window stays open so you can read the message above.
  pause
)
endlocal
