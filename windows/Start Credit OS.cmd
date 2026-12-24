@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "interpreter="
set "bootstrap=%~dp0bootstrap.py"
set "log=%TEMP%\credit-os-start.log"
if not exist "%~dp0python-path.txt" goto configure
set /p "interpreter=" < "%~dp0python-path.txt"
setlocal EnableDelayedExpansion
if not defined interpreter goto configure
if not "!interpreter:"=!"=="!interpreter!" goto configure
if not "!interpreter:~1,2!"==":\" goto configure
if /i not "!interpreter:~-4!"==".exe" goto configure
if not exist "!interpreter!" goto configure
if not exist "!bootstrap!" (
    >"!log!" echo The Windows bootstrap script is missing.
    goto unavailable
)
"!interpreter!" -I -B "!bootstrap!" 2>"!log!"
set "result=!errorlevel!"
if "!result!"=="0" exit /b 0
if "!result!"=="2" goto refused
:unavailable
echo Credit OS could not start. See credit-os-start.log in your temporary folder for details.
pause >nul
exit /b 1
:configure
echo The managed interpreter is missing or invalid. Restore the interpreter configuration.
:refused
pause >nul
exit /b 2
