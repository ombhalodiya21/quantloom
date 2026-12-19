@echo off
setlocal
cd /d "%~dp0"

echo [QuantLoom] Installing Python backend and building the web workspace...

if not exist ".venv\Scripts\python.exe" (
    where py >nul 2>nul
    if not errorlevel 1 (
        py -3.12 -m venv .venv 2>nul || py -3 -m venv .venv
    ) else (
        python -m venv .venv
    )
    if errorlevel 1 (
        echo [QuantLoom] ERROR: Python 3.12+ is required to create .venv.
        exit /b 1
    )
)

".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
".venv\Scripts\python.exe" -m pip install -e ".[dev]"
if errorlevel 1 (
    echo [QuantLoom] ERROR: Python dependency installation failed.
    exit /b 1
)

pushd web
if not exist "node_modules" (
    call npm install
) else (
    call npm install --prefer-offline --no-audit --no-fund
)
if errorlevel 1 (
    popd
    echo [QuantLoom] ERROR: npm dependency installation failed.
    exit /b 1
)
call npm run build
if errorlevel 1 (
    popd
    echo [QuantLoom] ERROR: Frontend production build failed.
    exit /b 1
)
popd

echo [QuantLoom] Installation complete. Run run.bat to launch http://127.0.0.1:8000
exit /b 0
