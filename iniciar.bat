@echo off
cd /d "%~dp0"
if not exist .venv (
  echo Preparando o ambiente pela primeira vez...
  python -m venv .venv
)
call .venv\Scripts\activate.bat
python -m pip install -q --upgrade -r requirements.txt
start "" http://127.0.0.1:5000
python app.py
pause
