@echo off
setlocal
cd /d "%~dp0"
echo ===============================================
echo Smart Lab Remote - Admin Setup
echo ===============================================
py --version
if errorlevel 1 (
  echo Python launcher 'py' was not found. Ask the college IT administrator to install an approved Python 3.10+ version.
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  py -m venv .venv
  if errorlevel 1 goto :error
)
call .venv\Scripts\activate.bat
if errorlevel 1 goto :error
python -m pip install --upgrade pip
if errorlevel 1 goto :blocked
python -m pip install -r requirements.txt
if errorlevel 1 goto :blocked
python -m server.cli init-db
if errorlevel 1 goto :error
echo.
echo Dependencies installed and database initialized.
echo Next run: create_admin.bat
pause
exit /b 0

:blocked
echo.
echo Package installation was blocked or failed.
echo Do not bypass Device Guard or college security policy.
echo Ask the college IT administrator to approve the Flask dependency in requirements.txt.
pause
exit /b 1
:error
echo Setup failed. Review the error above or ask the college IT administrator.
pause
exit /b 1
