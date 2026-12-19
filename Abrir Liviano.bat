@echo off
where pyw >nul 2>nul
if errorlevel 1 (
  echo Falta instalar Python: https://www.python.org/downloads/
  pause
  exit /b 1
)
start "" pyw -3 "%~dp0Liviano.pyw"
