@echo off
setlocal
cd /d "%~dp0"
echo ===============================================
echo Smart Lab Remote Admin - token-fix-v5
echo Folder: %CD%
echo ===============================================
if not exist ".venv\Scripts\python.exe" (
  echo Python virtual environment not found.
  echo Run setup_admin.bat after college IT approves the Python packages.
  pause
  exit /b 1
)
call .venv\Scripts\activate.bat
set LAB_HOST=127.0.0.1
set LAB_PORT=5000
python app.py
pause
