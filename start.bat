@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\pythonw.exe" call "%~dp0setup.bat"
if not exist ".venv\Scripts\pythonw.exe" goto fail

start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0run.py" %*
exit /b 0

:fail
echo.
echo Not set up yet. Run setup.bat first.
pause
exit /b 1
