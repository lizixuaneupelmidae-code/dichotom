@echo off
REM Double-click to open the editor. Drop a project folder on this file to open that one.
cd /d "%~dp0"
set "PROJ=%~1"
if "%PROJ%"=="" set "PROJ=examples/dryinidae"
python run.py ui "%PROJ%"
pause
