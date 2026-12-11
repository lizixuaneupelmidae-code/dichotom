@echo off
REM Double-click to create a new empty project next to this file.
cd /d "%~dp0"
set /p NAME=项目文件夹名（同时作为默认标题）:
if "%NAME%"=="" goto :eof
python run.py new "%~dp0%NAME%" --title "%NAME%" --open
pause
