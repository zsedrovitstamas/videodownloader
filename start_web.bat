@echo off
rem Bongeszos felulet inditasa Windows alatt (elso inditaskor telepit, kesobb frissit).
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

".venv\Scripts\python.exe" -m pip install -q -U -r requirements.txt
if errorlevel 1 echo Figyelem: a frissites nem sikerult, a meglevo verzioval folytatom.
rem A Facebook bongeszoutanzast var (curl_cffi); kulon lepes, hogy a hibaja ne akassza meg a tobbi frissitest.
".venv\Scripts\python.exe" -m pip install -q -U "yt-dlp[curl-cffi]"
if errorlevel 1 echo Figyelem: a curl_cffi nem telepitheto, a Facebook egyes videoi hibat adhatnak.

echo A bongeszo hamarosan megnyilik. Leallitas: zard be ezt az ablakot.
".venv\Scripts\python.exe" web_app.py
pause
