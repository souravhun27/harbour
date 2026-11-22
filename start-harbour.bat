@echo off
rem Starts the Harbour API (port 8000) and website (port 5173) in two windows.
start "Harbour API" cmd /k "cd /d "%~dp0backend" && .venv\Scripts\python.exe -m alembic upgrade head && .venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000"
start "Harbour Website" cmd /k "cd /d "%~dp0frontend" && npm.cmd run dev"
timeout /t 10 /nobreak >nul
start "" http://127.0.0.1:5173
