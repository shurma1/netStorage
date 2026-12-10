@echo off
setlocal
set "NETSTORAGE_CONNECT_DIR=%~dp0"
set "NS_MODE=ConnectR"
if /I "%~1"=="/remove" set "NS_MODE=Remove"
if not exist "%ProgramFiles%\NetStorageRclone\connectR.cmd" (
    echo Run autoinstall.cmd as administrator first.
    pause
    exit /b 1
)
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%ProgramFiles%\NetStorageRclone\ConnectZ.ps1" -Mode %NS_MODE%
set "NS_RC=%ERRORLEVEL%"
if not "%NS_RC%"=="0" pause
exit /b %NS_RC%
