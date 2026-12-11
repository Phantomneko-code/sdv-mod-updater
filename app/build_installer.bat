@echo off
setlocal EnableDelayedExpansion
title Build SDV Mod Updater installer
cd /d "%~dp0"

echo ===============================================
echo   SDV Mod Updater - one-click build
echo ===============================================
echo   This bumps the version, then builds
echo   "SDV Mod Updater Setup ^<version^>.exe" in dist\.
echo   PyInstaller, pywebview and Inno Setup are
echo   installed on this PC if they are missing.
echo.
echo   Usage:  build_installer.bat            (bump patch: 1.1.0 -^> 1.1.1)
echo           build_installer.bat minor      (1.1.0 -^> 1.2.0)
echo           build_installer.bat major      (1.1.0 -^> 2.0.0)
echo           build_installer.bat 2.3.1      (set this exact version)
echo           build_installer.bat same       (rebuild, keep the version)
echo           build_installer.bat --keep-open (leave a running app alone)
echo.
echo   Any copy of the app that is still running is closed
echo   first, so the exe can be replaced. The new exe is
echo   then started and tested; the installer is built,
echo   installed into a throwaway folder, tested and
echo   uninstalled. Any failure stops the build.
echo.
rem --keep-open anywhere on the command line: don't touch a running app.
set "KEEPOPEN="
for %%a in (%*) do if /i "%%~a"=="--keep-open" set "KEEPOPEN=1"

call :close_running || goto :fail
if /i "%~1"=="same" goto :haveversion
if /i "%~1"=="--keep-open" goto :haveversion

set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY (
    echo Python 3.8+ is needed. Get it from https://www.python.org/downloads/
    pause & exit /b 1
)

echo == 1/7  Bumping the version
if "%~1"=="" (
    %PY% tools\bump_version.py patch || goto :fail
) else if /i not "%~1"=="--keep-open" (
    %PY% tools\bump_version.py %~1 || goto :fail
)
goto :installdeps

:haveversion
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY (
    echo Python 3.8+ is needed. Get it from https://www.python.org/downloads/
    pause & exit /b 1
)
echo == 1/7  Keeping the current version

:installdeps
for /f "tokens=2 delims== " %%v in ('findstr /b /c:"APP_VERSION" launcher.py') do set "VERSION=%%~v"
set "VERSION=!VERSION:"=!"
echo     Version: !VERSION!

echo.
echo == 2/7  Installing PyInstaller and pywebview (if needed)
%PY% -m pip install --upgrade pyinstaller pywebview || goto :fail

echo.
echo == 3/7  Building SDVModUpdater.exe
%PY% -m PyInstaller --noconfirm --clean --onefile --console ^
    --name SDVModUpdater ^
    --icon "%~dp0installer\app.ico" ^
    --version-file "%~dp0version_info.txt" ^
    --add-data "%~dp0ui;ui" ^
    --add-data "%~dp0python\sdv_mod_updater.py;." ^
    --hidden-import webview --hidden-import webview.platforms.edgechromium ^
    --collect-all webview --collect-all clr_loader --collect-all pythonnet ^
    --distpath dist --workpath build --specpath build ^
    launcher.py || goto :fail

echo.
echo == 4/7  Looking for Inno Setup
set "ISCC="
if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if not defined ISCC (
    echo     Not installed - installing with winget...
    winget install --id JRSoftware.InnoSetup --silent --accept-package-agreements --accept-source-agreements
    if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
)
if not defined ISCC (
    echo     Couldn't find ISCC.exe. Install Inno Setup 6 from https://jrsoftware.org/isdl.php and run this again.
    goto :fail
)

echo.
echo == 5/7  Testing the exe it just built
%PY% tools\smoke_test.py "dist\SDVModUpdater.exe" --expect-version !VERSION! || goto :testfail

echo.
echo == 6/7  Building the installer
rem An older Setup exe of another version would just sit there and confuse things.
if exist "dist\SDV Mod Updater Setup *.exe" del /q "dist\SDV Mod Updater Setup *.exe"
"%ISCC%" "/DAppVersion=!VERSION!" "installer\SDVModUpdater.iss" || goto :fail

echo.
echo == 7/7  Installing it for real and testing what it installs
%PY% tools\install_test.py "dist\SDV Mod Updater Setup !VERSION!.exe" --expect-version !VERSION! || goto :testfail

echo.
echo ===============================================
echo   Done:  dist\SDV Mod Updater Setup !VERSION!.exe
echo          dist\SDVModUpdater.exe
echo   Tested: the exe starts, answers and runs the engine;
echo           the installer installs it, the shortcut works,
echo           and the uninstaller cleans up.
echo ===============================================
start "" "dist"
pause
exit /b 0

:close_running
rem Close any copy of the app so dist\SDVModUpdater.exe can be replaced.
if defined KEEPOPEN (
    echo == 0/7  --keep-open: not touching a running copy of the app
    set "RUNNING="
    for /f "tokens=2 delims=," %%p in ('tasklist /fi "imagename eq SDVModUpdater.exe" /fo csv /nh 2^>nul') do set "RUNNING=1"
    if defined RUNNING (
        echo     But the app is running, so dist\SDVModUpdater.exe cannot be replaced.
        echo     Close the app, or run this without --keep-open.
        exit /b 1
    )
    exit /b 0
)
set "RUNNING="
for /f "tokens=2 delims=," %%p in ('tasklist /fi "imagename eq SDVModUpdater.exe" /fo csv /nh 2^>nul') do set "RUNNING=1"
if not defined RUNNING (
    echo == 0/7  No copy of the app is running
    exit /b 0
)
echo == 0/7  Closing the copy of the app that is running...
taskkill /f /im SDVModUpdater.exe >nul 2>nul
rem Give Windows a moment to release the exe and its _MEI temp folder.
ping -n 3 127.0.0.1 >nul
for /f "tokens=2 delims=," %%p in ('tasklist /fi "imagename eq SDVModUpdater.exe" /fo csv /nh 2^>nul') do (
    echo     Could not close it ^(pid %%~p^). Close the app window and run this again.
    exit /b 1
)
echo     Closed.
exit /b 0

:testfail
echo.
echo ===============================================
echo   The build FAILED its test.
echo   Nothing here is fit to ship, so do not hand out
echo   dist\ - read the FAIL line above. The app's own
echo   output is printed with it.
echo ===============================================
pause
exit /b 1

:fail
echo.
echo Build failed - see the messages above.
pause
exit /b 1
