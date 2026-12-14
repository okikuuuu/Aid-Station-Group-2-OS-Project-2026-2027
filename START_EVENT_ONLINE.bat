@echo off
title LIVE Aid Station Marathon System (Global 4G/5G Online)
cd /d "%~dp0"
cls

echo ======================================================================
echo    STARTING AID STATION LIVE MARATHON SYSTEM (GLOBAL ONLINE)
echo ======================================================================
echo.

set PY_CMD=

if exist "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" (
    set PY_CMD="%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
    goto RUN
)

where py >nul 2>nul
if %ERRORLEVEL% EQU 0 (
    set PY_CMD=py
    goto RUN
)

where python >nul 2>nul
if %ERRORLEVEL% EQU 0 (
    set PY_CMD=python
    goto RUN
)

echo [ERROR] Python not found in PATH or standard directory!
pause
exit /b 1

:RUN
echo [OK] Using Python: %PY_CMD%
echo [INFO] Starting web server and generating global mobile link...
echo.
start http://localhost:5000
%PY_CMD% -u app.py 5000
pause
