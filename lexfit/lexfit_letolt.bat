@echo off
rem LEXFIT letolto: a Letoltesek mappaban levo lexfit_export.json alapjan.
chcp 65001 >nul
cd /d "%~dp0"
set "PY=python"
if exist "..\.venv\Scripts\python.exe" set "PY=..\.venv\Scripts\python.exe"
set "EXPORT=%USERPROFILE%\Downloads\lexfit_export.json"
if not exist "%EXPORT%" (echo Nem talalom: %EXPORT% & echo Futtasd elobb a gyujtot a Lexfit oldalon. & pause & exit /b 1)
set "CEL=%~1"
if "%CEL%"=="" set /p "CEL=Hova toltsem? (pl. \\NAS\video\Lexfit vagy D:\Lexfit): "
"%PY%" lexfit_letolto.py "%EXPORT%" "%CEL%"
pause
