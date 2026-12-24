@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "ERRORLEVEL="
set "interpreter="
set "log=%TEMP%\credit-os-start.log"
chcp 65001 >nul
(set /p "interpreter=" < "%~dp0python-path.txt") 2>nul
if not defined interpreter goto configure
if "%interpreter:~0,1%"=="﻿" set "interpreter=%interpreter:~1%"
if "%interpreter:~1,2%"==":\" goto absolute
if "%interpreter:~1,2%"==":/" goto absolute
if not "%interpreter:~0,2%"=="\\" goto configure
:absolute
if /i not "%interpreter:~-4%"==".exe" goto configure
if not exist "%interpreter%" goto configure
if exist "%interpreter%\" goto configure
ver >nul
("%interpreter%" -I -B "%~dp0bootstrap.py" 2>"%log%" && exit /b 0) 2>nul
if not errorlevel 3 if errorlevel 2 goto refused
if errorlevel 1 goto unavailable
if not errorlevel 0 goto unavailable
if not exist "%log%" goto unavailable
echo Credit OS may already be open. Use the open window, or close it and start again.
goto done
:unavailable
echo Credit OS could not start. See credit-os-start.log in your temporary folder for details.
pause >nul
exit /b 1
:configure
set "reason=The managed interpreter is missing or invalid."
(>"%log%" echo %reason% Restore the interpreter configuration.) 2>nul
echo %reason% Restore the interpreter configuration.
goto done
:refused
echo See credit-os-start.log in your temporary folder for details.
:done
pause >nul
exit /b 2
