@echo off
title Stardew Valley Mod Updater
rem Run from the project root: bridge.py reads python/sdv_mod_updater.py and ui/index.html from here.
cd /d "%~dp0"

rem Find a Python to run the local updater app.
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (
    where python >nul 2>nul && set "PY=python"
)
if not defined PY (
    echo Python 3.8 or newer is needed to run this app.
    echo Get it from https://www.python.org/downloads/ ^(tick "Add python.exe to PATH"^)
    echo.
    pause
    exit /b 1
)

%PY% bridge.py %*
if errorlevel 1 pause
