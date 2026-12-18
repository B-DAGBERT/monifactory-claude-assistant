@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Lance d'abord Installer.bat dans ce dossier.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -m monifactory_assistant.commands.mcp install
set "rc=%ERRORLEVEL%"
pause
exit /b %rc%
