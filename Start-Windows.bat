@echo off
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (python gateway.py) else (py -3 gateway.py)
pause
