@echo off
rem Kozos edzesvideo-felulet a TV-hez. A TV bongeszojeben a kiirt cimet nyisd meg.
cd /d "%~dp0"
if exist "..\.venv\Scripts\python.exe" (
    "..\.venv\Scripts\python.exe" tv_server.py
) else (
    python tv_server.py
)
pause
