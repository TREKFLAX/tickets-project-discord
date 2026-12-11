@echo off
cd /d "%~dp0"
python -m venv .venv
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install -r requirements.txt
if not exist ".env" copy ".env.example" ".env"
echo.
echo Instalacion terminada. Edita .env y config.py.
pause
