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

echo Building standalone single-file HUBscrcpy.exe with Nuitka...
python -m nuitka --onefile --windows-console-mode=disable --enable-plugin=tk-inter --include-package=customtkinter --include-package-data=customtkinter --windows-icon-from-ico=assets/icon.ico --include-data-dir=assets=assets --include-data-dir=scrcpy=scrcpy --company-name="HUBscrcpy" --product-name="HUBscrcpy" --file-description="HUBscrcpy Desktop Launcher" --output-dir=dist_nuitka --output-filename=HUBscrcpy.exe main.py
if %ERRORLEVEL% NEQ 0 (
    echo Nuitka build failed with exit code %ERRORLEVEL%.
    exit /b %ERRORLEVEL%
)

echo.
echo Build succeeded: dist_nuitka\HUBscrcpy.exe
echo You can copy dist_nuitka\HUBscrcpy.exe anywhere and run it standalone.
endlocal
