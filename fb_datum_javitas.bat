@echo off
rem Datum nelkul (0000-00-00) letoltott Facebook-videok atnevezese. Elobb csak kiirja a tervet, utana kerdez.
cd /d "%~dp0"
".venv\Scripts\python.exe" -m pip install -q -U "yt-dlp[curl-cffi]"
".venv\Scripts\python.exe" fb_datum_javito.py --browser firefox --max 5
echo.
choice /M "Az elso 5 terve fent latszik. Atnevezzem MINDET"
if errorlevel 2 goto :eof
".venv\Scripts\python.exe" fb_datum_javito.py --browser firefox --vegrehajt
pause
