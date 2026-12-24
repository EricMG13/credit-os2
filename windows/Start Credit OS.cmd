@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "interpreter="
set "bootstrap=%~dp0bootstrap.py"
set "log=%TEMP%\credit-os-start.log"
if not exist "%~dp0python-path.txt" goto configure
chcp 65001 >nul
set /p "interpreter=" < "%~dp0python-path.txt"
setlocal EnableDelayedExpansion
if not defined interpreter goto configure
rem Strip the UTF-8 byte-order mark when PowerShell wrote the path file.
if "!interpreter:~0,1!"=="﻿" set "interpreter=!interpreter:~1!"
if not "!interpreter:"=!"=="!interpreter!" goto configure
if not "!interpreter:~1,2!"==":\" goto configure
if /i not "!interpreter:~-4!"==".exe" goto configure
if not exist "!interpreter!" goto configure
if not exist "!bootstrap!" (
    >"!log!" echo The Windows bootstrap script is missing.
    goto unavailable
)
"!interpreter!" -I -B "!bootstrap!" 2>"!log!"
if errorlevel 3 goto unavailable
if errorlevel 2 goto refused
if not errorlevel 1 if errorlevel 0 exit /b 0
:unavailable
echo Credit OS could not start. See credit-os-start.log in your temporary folder for details.
pause >nul
exit /b 1
:configure
echo The managed interpreter is missing or invalid. Restore the interpreter configuration.
goto done
:refused
echo See credit-os-start.log in your temporary folder for details.
:done
pause >nul
exit /b 2
