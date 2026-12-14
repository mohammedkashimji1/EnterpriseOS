@echo off
setlocal
set "NEXT_TELEMETRY_DISABLED=1"
set "PIP_DISABLE_PIP_VERSION_CHECK=1"
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    python -m venv .venv || goto :failed
)
if not exist ".venv\ready-v1" (
    .venv\Scripts\python.exe -m pip install -r requirements-postgres.txt || goto :failed
    echo installed>.venv\ready-v1
)
if not exist "web\out\index.html" goto :build
if exist "web\out\version-0.2.0.txt" goto :start
:build
if not exist "web\node_modules\.bin\next.cmd" (
    call npm.cmd --prefix web ci --no-audit --no-fund || goto :failed
)
call npm.cmd --prefix web run build || goto :failed
:start
.venv\Scripts\python.exe local.py serve --open
if errorlevel 1 goto :failed
exit /b 0
:failed
echo EnterpriseOS could not start. See the error above.
pause
exit /b 1
