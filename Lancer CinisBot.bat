@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Premiere installation : creation de l'environnement Python...
    py -3 -m venv .venv || python -m venv .venv
    ".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
)
if not exist "config.json" (
    copy config.example.json config.json >nul
    echo config.json cree : colle le token du bot dedans ^(voir README.md^), puis relance.
    notepad config.json
    pause
    exit /b
)
".venv\Scripts\python.exe" bot.py
pause
