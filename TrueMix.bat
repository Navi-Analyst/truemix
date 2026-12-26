@echo off
rem Start TrueMix on this PC only (local mode, with the Run page). Close this window to stop it.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" goto :novenv
".venv\Scripts\python.exe" -m src.local
echo.
echo TrueMix has stopped.
pause
exit /b 0

:novenv
echo TrueMix could not find its Python environment, the .venv folder, in %~dp0
echo Set it up first: see the README.
pause
exit /b 1
