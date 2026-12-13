@echo off
rem KINETO-FLEX kurzus letolto: a Letoltesek mappaban levo kineto_export.json alapjan.
chcp 65001 >nul
cd /d "%~dp0"
set "PY=python"
if exist "..\.venv\Scripts\python.exe" set "PY=..\.venv\Scripts\python.exe"
set "EXPORT=%USERPROFILE%\Downloads\kineto_export.json"
if not exist "%EXPORT%" (echo Nem talalom: %EXPORT% & echo Futtasd elobb a gyujtot a kineto-flex oldalon. & pause & exit /b 1)
set "CEL=%~1"
if "%CEL%"=="" set /p "CEL=Hova toltsem? (pl. \\NAS\video\Kineto vagy D:\Kineto): "
set "MAX=%~2"
if "%MAX%"=="" set "MAX=1080"
"%PY%" kineto_letolto.py "%EXPORT%" "%CEL%" --max %MAX%
pause
