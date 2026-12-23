@echo off
setlocal
cd /d "%~dp0"

powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0run-ollama-windows.ps1" %*

if errorlevel 1 (
  echo.
  echo Ocorreu um erro ao iniciar o projeto.
  pause
)
endlocal
