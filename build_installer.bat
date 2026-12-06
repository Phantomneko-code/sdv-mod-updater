@echo off
setlocal
title Building SDV Mod Updater installer
cd /d "%~dp0"

echo === 1/4  Finding Python 3.12 or 3.13 for the build ===
rem The build uses a slightly older Python on purpose: PyInstaller and py7zr
rem support it fully. Your normal Python is not touched.
set "PY="
for %%V in (3.13 3.12) do (
    if not defined PY (
        py -%%V -c "import sys" >nul 2>nul && set "PY=py -%%V"
    )
)
if not defined PY (
    echo Python 3.12 not found - installing it with the Python install manager...
    py install 3.12
    py -3.12 -c "import sys" >nul 2>nul && set "PY=py -3.12"
)
if not defined PY (
    echo.
    echo Couldn't get Python 3.12. Install it from python.org, then run this again.
    goto :fail
)
echo Using: %PY%

echo.
echo === 2/4  Setting up build tools ===
if not exist ".build-venv\Scripts\python.exe" (
    %PY% -m venv .build-venv || goto :fail
)
set "VPY=.build-venv\Scripts\python.exe"
"%VPY%" -m pip install --quiet --upgrade pip
"%VPY%" -m pip install --quiet pyinstaller py7zr || goto :fail

echo.
echo === 3/4  Building SDV Mod Updater.exe ===
"%VPY%" -m PyInstaller --noconfirm --clean --onedir --console ^
    --name "SDV Mod Updater" --collect-submodules py7zr ^
    --distpath dist --workpath build sdv_mod_updater.py || goto :fail

for /f "tokens=2 delims== " %%v in ('findstr /b /c:"APP_VERSION =" sdv_mod_updater.py') do set "VER=%%~v"
echo Version %VER%

echo.
echo === 4/4  Building the installer ===
set "ISCC="
if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if not defined ISCC (
    echo Inno Setup not found - installing it with winget...
    winget install -e --id JRSoftware.InnoSetup --scope user --accept-package-agreements --accept-source-agreements
    if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
    if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
)
if not defined ISCC (
    echo.
    echo Couldn't find Inno Setup. Install it from jrsoftware.org/isdl.php, then run this again.
    echo The program itself is already built in: dist\SDV Mod Updater\
    goto :fail
)
"%ISCC%" /Q /DMyAppVersion=%VER% "installer\SDV Mod Updater.iss" || goto :fail

echo.
echo === Making the release zips ===
if not exist Release mkdir Release
set "STAGE=build\release"
if exist "%STAGE%" rmdir /s /q "%STAGE%"
mkdir "%STAGE%\installer" "%STAGE%\python"
copy /y "dist\SDV Mod Updater Setup %VER%.exe" "%STAGE%\installer\" >nul
copy /y "installer\README - Installer.txt" "%STAGE%\installer\README.txt" >nul
copy /y sdv_mod_updater.py "%STAGE%\python\" >nul
copy /y "Update Mods.bat" "%STAGE%\python\" >nul
copy /y "installer\README - Python script.txt" "%STAGE%\python\README.txt" >nul
powershell -NoProfile -Command "Compress-Archive -Force -Path '%STAGE%\installer\*' -DestinationPath 'Release\SDV Mod Updater %VER% - Installer.zip'; Compress-Archive -Force -Path '%STAGE%\python\*' -DestinationPath 'Release\SDV Mod Updater %VER% - Python script.zip'" || goto :fail

echo.
echo ============================================================
echo  Done!  Upload these from the Release folder:
echo    SDV Mod Updater %VER% - Installer.zip
echo    SDV Mod Updater %VER% - Python script.zip
echo ============================================================
explorer Release
pause
exit /b 0

:fail
echo.
echo Build failed - see the messages above.
pause
exit /b 1
