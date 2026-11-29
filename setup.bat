@echo off
setlocal
cd /d "%~dp0"

set "PY="
call :trypy "py -3.11"
if not defined PY call :trypy "py -3"
if not defined PY call :trypy "python"
if not defined PY goto nopython

echo [1/3] Python found: %PY%

if not exist ".venv\Scripts\python.exe" (
    echo [2/3] Creating .venv ...
    %PY% -m venv ".venv"
)
if not exist ".venv\Scripts\python.exe" goto fail

echo [3/3] Installing dependencies ...
".venv\Scripts\python.exe" -m pip install --upgrade pip --quiet
".venv\Scripts\python.exe" -m pip install -r "requirements.txt"
if errorlevel 1 goto fail

echo.
echo Environment ready. Double-click start.bat to run.
pause
exit /b 0

:trypy
%~1 -c "import sys" 1>nul 2>nul
if not errorlevel 1 set "PY=%~1"
goto :eof

:nopython
echo.
echo Python 3.9+ not found.
echo Install Python from python.org and tick "Add Python to PATH".
pause
exit /b 1

:fail
echo.
echo Setup failed. See the messages above.
pause
exit /b 1
