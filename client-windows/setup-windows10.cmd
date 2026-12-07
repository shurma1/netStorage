@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup-windows10.ps1" %*
set "NS_EXIT=%errorlevel%"
if not "%NS_EXIT%"=="0" pause
exit /b %NS_EXIT%
