@echo off
rem YouTube Shorts letöltő indítása Windows alatt (első indításkor telepít, később frissít).
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
    echo Nincs telepitve Python. Toltsd le: https://www.python.org/downloads/ ^(telepiteskor pipald be az "Add python.exe to PATH" opciot^)
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo Elso inditas: kornyezet letrehozasa...
    python -m venv .venv
)

rem A YouTube gyakran valtozik, ezert minden inditaskor frissitjuk a yt-dlp-t.
".venv\Scripts\python.exe" -m pip install -q -U -r requirements.txt
if errorlevel 1 echo Figyelem: a frissites nem sikerult, a meglevo verzioval folytatom.

".venv\Scripts\python.exe" shorts_gui.py
if errorlevel 1 pause
