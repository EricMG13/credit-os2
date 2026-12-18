@echo off
setlocal
set "CREDIT_OS_PROOF_BROWSER="
pushd "%~dp0" || exit /b 1

uv sync --locked || goto failed
call npm.cmd --prefix web ci --no-audit --no-fund || goto failed
set "NEED_BUILD="
if not exist "web\dist\index.html" set "NEED_BUILD=1"
if not exist "web\dist\connected.html" set "NEED_BUILD=1"
if not exist "web\dist\snapshot-assets\snapshot.js" set "NEED_BUILD=1"
if not exist "web\dist\snapshot-assets\snapshot.css" set "NEED_BUILD=1"
if defined NEED_BUILD (
    call npm.cmd --prefix web run build || goto failed
)
call npm.cmd --prefix web run proof:connected || goto failed

popd
exit /b 0

:failed
popd
exit /b 1
