@echo off
cd /d "%~dp0"
if not exist .venv (
  python -m venv .venv
  call .venv\Scripts\activate.bat
  pip install -r requirements.txt
) else (
  call .venv\Scripts\activate.bat
)
if not exist data\results.db (
  python clear_results.py
)
echo.
echo Starting results server on http://0.0.0.0:8787
echo Bench PC IP for Pi config: see config\server.json
python -m uvicorn server.app:app --host 0.0.0.0 --port 8787
