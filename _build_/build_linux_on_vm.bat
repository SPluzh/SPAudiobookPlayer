@echo off
setlocal enabledelayedexpansion

set "VM_HOST=user@192.168.219.149"
set "VM_DIR=/home/user/SPAudiobookPlayer"
set "MODE=%~1"
if "%MODE%"=="" set "MODE=build"

set "SCRIPT_DIR=%~dp0"
for %%I in ("%SCRIPT_DIR%..") do set "REPO_ROOT=%%~fI"

echo === Checking SSH connection to %VM_HOST% ===
ssh -o BatchMode=yes -o ConnectTimeout=5 %VM_HOST% "echo Connected && df -h /home/user | tail -n 1"
if errorlevel 1 (
    echo [ERROR] Cannot connect to %VM_HOST% via SSH. Ensure the Ubuntu VM is running.
    exit /b 1
)

echo === Creating remote directories ===
ssh %VM_HOST% "mkdir -p %VM_DIR%/_build_/linux %VM_DIR%/src/resources/bin/linux"

echo === Syncing project files (excluding Windows binaries, data, __pycache__) ===
tar --exclude="src/resources/bin/*.dll" ^
    --exclude="src/resources/bin/*.exe" ^
    --exclude="src/data" ^
    --exclude="data" ^
    --exclude="__pycache__" ^
    --exclude="*.pyc" ^
    --exclude=".git" ^
    --exclude="_build_/build" ^
    --exclude="_build_/dist" ^
    -C "%REPO_ROOT%" -cf - src tests requirements.txt _build_/SPAudiobookPlayer_linux.spec _build_/build_linux.sh _build_/run_linux.sh _build_/linux | ^
    ssh %VM_HOST% "tar -C %VM_DIR% -xf -"
if errorlevel 1 (
    echo [ERROR] File sync failed.
    exit /b 1
)

echo === Normalizing line endings and permissions on VM ===
ssh %VM_HOST% "sed -i 's/\r$//' %VM_DIR%/_build_/build_linux.sh %VM_DIR%/_build_/run_linux.sh %VM_DIR%/_build_/linux/AppRun %VM_DIR%/_build_/linux/sp-audiobook-player.desktop && chmod +x %VM_DIR%/_build_/build_linux.sh %VM_DIR%/_build_/run_linux.sh %VM_DIR%/_build_/linux/AppRun"
if errorlevel 1 exit /b 1

if /I "%MODE%"=="test" (
    echo === Running pytest and translation checks on VM ===
    ssh %VM_HOST% "cd %VM_DIR% && source .venv/bin/activate && QT_QPA_PLATFORM=offscreen pytest && python tests/check_translations.py"
    exit /b %errorlevel%
)

if /I "%MODE%"=="run" (
    echo === Launching GUI on VM ===
    ssh %VM_HOST% "%VM_DIR%/_build_/run_linux.sh"
    exit /b %errorlevel%
)

if /I "%MODE%"=="appimage" (
    echo === Building AppImage and tar.gz on VM ===
    ssh %VM_HOST% "%VM_DIR%/_build_/build_linux.sh appimage"
    if errorlevel 1 exit /b 1

    if not exist "%SCRIPT_DIR%dist" mkdir "%SCRIPT_DIR%dist"
    echo === Downloading artifacts to %SCRIPT_DIR%dist ===
    scp "%VM_HOST%:%VM_DIR%/_build_/dist/*.AppImage" "%VM_HOST%:%VM_DIR%/_build_/dist/*.AppImage.sha256" "%VM_HOST%:%VM_DIR%/_build_/dist/*.tar.gz" "%VM_HOST%:%VM_DIR%/_build_/dist/*.tar.gz.sha256" "%SCRIPT_DIR%dist\"
    exit /b %errorlevel%
)

echo === Building PyInstaller onedir on VM ===
ssh %VM_HOST% "%VM_DIR%/_build_/build_linux.sh onedir"
exit /b %errorlevel%
