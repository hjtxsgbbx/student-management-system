@echo off
setlocal
cd /d "%~dp0backend" || exit /b 1
python -B -X utf8 tools\demo.py --core-teaching %*
if errorlevel 1 pause
