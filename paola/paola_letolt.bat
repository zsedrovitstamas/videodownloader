@echo off
rem PAOLA PILATES letolto: a Letoltesek mappaban levo paola_export.json alapjan.
chcp 65001 >nul
cd /d "%~dp0"
set "PY=python"
if exist "..\.venv\Scripts\python.exe" set "PY=..\.venv\Scripts\python.exe"
set "EXPORT=%USERPROFILE%\Downloads\paola_export.json"
if not exist "%EXPORT%" (echo Nem talalom: %EXPORT% & echo Futtasd elobb a gyujtot a Paola Pilates oldalon. & pause & exit /b 1)
set "CEL=%~1"
if "%CEL%"=="" set /p "CEL=Hova toltsem? (pl. \\NAS\video\Paola vagy D:\Paola): "
set "NYELV=%~2"
if "%NYELV%"=="" set /p "NYELV=Nyelv? (all / en / it, Enter = all, a teljes oldal): "
if "%NYELV%"=="" set "NYELV=all"
"%PY%" paola_letolto.py "%EXPORT%" "%CEL%" --lang %NYELV%
pause
