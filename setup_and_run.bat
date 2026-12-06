@echo off
cd /d "%~dp0"
where py >nul 2>nul || (echo Install Python 3.10+ first.& pause& exit /b 1)
if not exist ".venv\Scripts\python.exe" py -3 -m venv .venv
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
where arduino-cli >nul 2>nul || echo WARNING: arduino-cli is not on PATH.
".venv\Scripts\python.exe" -m streamlit run app.py
pause
