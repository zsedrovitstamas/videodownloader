@echo off
chcp 65001 >nul
rem Hianyos nevu Facebook-videok (0000-00-00 datum vagy csak "Facebook" cim) es csak datum cimu YouTube-videok atnevezese.
rem Elobb csak kiirja a tervet (mappankent 5 fajl), utana kerdez.
cd /d "%~dp0"
set "MAPPA1=%USERPROFILE%\Videos\YouTube letöltések"
set "MAPPA2=\\DS218\video\torna\Pilates"
".venv\Scripts\python.exe" -m pip install -q -U "yt-dlp[curl-cffi]"
".venv\Scripts\python.exe" fb_datum_javito.py "%MAPPA1%" "%MAPPA2%" --browser firefox --max 5
echo.
choice /M "Fent latszik a terv. Atnevezzem MINDET"
if errorlevel 2 goto :eof
".venv\Scripts\python.exe" fb_datum_javito.py "%MAPPA1%" "%MAPPA2%" --browser firefox --vegrehajt
pause
