@echo off
setlocal

if not exist "scrcpy\scrcpy.exe" (
    echo Missing scrcpy\scrcpy.exe.
    echo Download the official scrcpy Windows release and extract all files into python_app\scrcpy\ before building.
    exit /b 1
)
if not exist "scrcpy\adb.exe" (
    echo Missing scrcpy\adb.exe.
    echo Download the official scrcpy Windows release and extract all files into python_app\scrcpy\ before building.
    exit /b 1
)
if not exist "scrcpy\scrcpy-server" (
    echo Missing scrcpy\scrcpy-server.
    echo Make sure the complete official scrcpy folder is extracted into python_app\scrcpy\.
    exit /b 1
)
dir /b "scrcpy\*.dll" >nul 2>&1
if %ERRORLEVEL% NEQ 0 (
    echo Missing required .dll files in scrcpy\.
    echo Copy all .dll files from the official scrcpy release into python_app\scrcpy\.
    exit /b 1
)
if not exist "assets\icon.ico" (
    echo Missing assets\icon.ico.
    exit /b 1
)

echo Building standalone single-file HUBscrcpy.exe with PyInstaller...
pyinstaller --noconfirm --onefile --noupx --windowed --name "HUBscrcpy" --icon=assets/icon.ico --version-file=version_info.txt --add-data "assets;assets" --add-data "scrcpy;scrcpy" --collect-all customtkinter --hidden-import darkdetect --hidden-import packaging main.py
if %ERRORLEVEL% NEQ 0 (
    echo Build failed with exit code %ERRORLEVEL%.
    exit /b %ERRORLEVEL%
)

echo.
echo Build succeeded: dist\HUBscrcpy.exe
echo You can copy dist\HUBscrcpy.exe anywhere and run it standalone.
endlocal
