@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run setup_client.bat first.
  pause
  exit /b 1
)
if not exist "config.json" (
  echo config.json is missing. Copy config.example.json to config.json and edit it.
  pause
  exit /b 1
)
call .venv\Scripts\activate.bat
python agent.py
pause
