@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Run setup.bat first.
    pause
    exit /b 1
)

".venv\Scripts\python.exe" "build.py"
if errorlevel 1 goto fail
echo.
echo Build finished. See the dist folder.
pause
exit /b 0

:fail
echo.
echo Build failed.
pause
exit /b 1
