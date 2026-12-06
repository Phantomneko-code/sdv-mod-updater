@echo off
title Stardew Valley Mod Updater
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
    py -3 sdv_mod_updater.py %*
) else (
    python sdv_mod_updater.py %*
)
echo.
pause
