@echo off
title Clear all test runs
cd /d "%~dp0"

if not exist .venv (
  echo Creating Python environment...
  python -m venv .venv
  call .venv\Scripts\activate.bat
  pip install -r requirements.txt
) else (
  call .venv\Scripts\activate.bat
)

echo.
echo Clearing database and test_runs.xlsx ...
echo Close %CD%\sheets\test_runs.xlsx in Excel if open.
echo.

python clear_results.py
if errorlevel 1 (
  echo.
  echo Clear failed.
  pause
  exit /b 1
)

echo.
echo Done. test_runs.xlsx is empty. Database has 0 runs.
echo.
pause
