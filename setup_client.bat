@echo off
setlocal
cd /d "%~dp0"

REM Prefer the Python launcher, but also support installations that expose only python/python3.
set "PYTHON_CMD="
where py >nul 2>nul
if not errorlevel 1 set "PYTHON_CMD=py -3"

if not defined PYTHON_CMD (
  where python >nul 2>nul
  if not errorlevel 1 set "PYTHON_CMD=python"
)

if not defined PYTHON_CMD (
  where python3 >nul 2>nul
  if not errorlevel 1 set "PYTHON_CMD=python3"
)

if not defined PYTHON_CMD goto no_python

%PYTHON_CMD% --version
if errorlevel 1 goto no_python

%PYTHON_CMD% -m venv .venv
if errorlevel 1 goto failed

call .venv\Scripts\activate.bat
python -m pip install -r requirements.txt
if errorlevel 1 goto failed

if not exist config.json copy config.example.json config.json

echo.
echo Setup completed. Edit config.json with the Admin HTTPS URL and this PC's enrollment token.
echo Then run start_client.bat.
pause
exit /b 0

:no_python
echo Python was not found or could not be started.
echo Ask your college IT administrator to install or approve Python 3 and add it to PATH.
echo Then open a NEW Command Prompt and run setup_client.bat again.
pause
exit /b 1

:failed
echo Setup failed. Check the error above.
echo Do not bypass Device Guard or college security policy. Ask college IT to approve the required packages.
pause
exit /b 1
