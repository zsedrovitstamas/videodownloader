@echo off
rem LEXFIT letolto: a Letoltesek mappa legfrissebb lexfit_export*.json fajlja alapjan.
chcp 65001 >nul
cd /d "%~dp0"
set "PY=python"
if exist "..\.venv\Scripts\python.exe" set "PY=..\.venv\Scripts\python.exe"
set "CEL=%~1"
if "%CEL%"=="" set /p "CEL=Hova toltsem? (pl. \\NAS\video\Lexfit vagy D:\Lexfit): "
"%PY%" lexfit_letolto.py "%USERPROFILE%\Downloads" "%CEL%"
pause
