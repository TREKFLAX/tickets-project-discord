@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo No existe el entorno virtual. Ejecuta primero instalar.bat
  pause
  exit /b 1
)
.venv\Scripts\python.exe main.py
pause
