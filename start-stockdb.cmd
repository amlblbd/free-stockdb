@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
python "%~dp0integrations\chatgpt\start-all.py"
if errorlevel 1 (
    echo Startup failed. Check the error above.
) else (
    echo Startup completed. Database and tunnel are running in the background.
)
pause
