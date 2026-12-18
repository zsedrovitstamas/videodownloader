@echo off
rem Az "Otthoni edzes" app csomagolasa es telepitese az LG TV-re (webOS CLI kell hozza, lasd README).
cd /d "%~dp0"
if exist "..\.venv\Scripts\python.exe" (
    "..\.venv\Scripts\python.exe" tv_app.py %*
) else (
    python tv_app.py %*
)
pause
