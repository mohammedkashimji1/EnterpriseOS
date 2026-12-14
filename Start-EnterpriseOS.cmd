@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    python -m venv .venv || goto :failed
)
if not exist ".venv\ready-v1" (
    .venv\Scripts\python.exe -m pip install -r requirements-postgres.txt || goto :failed
    echo installed>.venv\ready-v1
)
if not exist "web\out\index.html" (
    call npm.cmd --prefix web ci --no-audit --no-fund || goto :failed
    call npm.cmd --prefix web run build || goto :failed
)
.venv\Scripts\python.exe local.py serve --open
if errorlevel 1 goto :failed
exit /b 0
:failed
echo EnterpriseOS could not start. See the error above.
pause
exit /b 1
