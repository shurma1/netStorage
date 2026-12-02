@echo off
setlocal
set /p "NS_USER=NetStorage username: "
if not defined NS_USER exit /b 1
powershell.exe -NoProfile -Command "if ($env:NS_USER -cnotmatch '^[a-z][a-z0-9_-]{0,30}$') { exit 1 }"
if errorlevel 1 exit /b 1
net use Z: \\NETSTORAGE\storage * /user:NETSTORAGE\%NS_USER% /persistent:yes
if errorlevel 1 pause
