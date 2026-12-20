@echo off
setlocal
set "NEXT_TELEMETRY_DISABLED=1"
set "PIP_DISABLE_PIP_VERSION_CHECK=1"
cd /d "%~dp0"
title EnterpriseOS - Local workspace
echo EnterpriseOS - Local workspace
echo Keep this window open while using the app.
if not exist "local.py" goto :extract
if not exist "backend\dashboard.py" goto :extract
if exist ".venv\Scripts\python.exe" goto :dependencies
echo Preparing the local Python environment...
py -3.13 -V >nul 2>&1
if not errorlevel 1 goto :py313
python -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1
if not errorlevel 1 goto :python
py -3 -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1
if errorlevel 1 goto :needpython
py -3 -m venv .venv || goto :failed
goto :dependencies
:py313
py -3.13 -m venv .venv || goto :failed
goto :dependencies
:python
python -m venv .venv || goto :failed
:dependencies
if not exist ".venv\ready-v2" (
    echo Installing Python dependencies. The first start needs internet access.
    .venv\Scripts\python.exe -m pip install -r requirements-postgres.txt || goto :failed
    echo installed>.venv\ready-v2
)
.venv\Scripts\python.exe -m backend.dashboard >nul 2>&1
if not errorlevel 1 goto :start
if not exist "web\package.json" goto :needbundle
:build
node --version >nul 2>&1
if errorlevel 1 goto :neednode
where.exe npm.cmd >nul 2>&1
if errorlevel 1 goto :neednode
if not exist "web\node_modules\.bin\next.cmd" (
    echo Installing the web dependencies...
    call npm.cmd --prefix web ci --no-audit --no-fund || goto :failed
)
echo Building the dashboard. This can take a few minutes...
call npm.cmd --prefix web run build || goto :failed
.venv\Scripts\python.exe -m backend.dashboard || goto :needbundle
:start
echo Starting EnterpriseOS. Allow time for database recovery after an interrupted shutdown.
echo Once the server is ready, open http://127.0.0.1:8421/ on this computer.
.venv\Scripts\python.exe local.py serve --open
if errorlevel 1 goto :failed
exit /b 0
:extract
echo Extract the entire ZIP first. Open this launcher from the extracted folder.
goto :help
:needpython
echo Python was not found. Install Python 3.13 with the Windows launcher and try again.
goto :help
:needbundle
echo The dashboard is missing or does not match the server.
echo Extract the complete EnterpriseOS-Windows package from a successful private build.
goto :help
:neednode
echo Use the prebuilt EnterpriseOS-Windows package or install Node.js 22 with npm to build from source.
goto :help
:failed
echo EnterpriseOS could not start. Check the error message above.
:help
if exist "EnterpriseOS-Preview.html" echo To explore sample orders without a server, double-click EnterpriseOS-Preview.html.
pause
exit /b 1
