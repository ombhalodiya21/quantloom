@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    call "%~dp0install.bat"
    if errorlevel 1 exit /b 1
)

if not exist "web\dist\index.html" (
    pushd web
    if not exist "node_modules" call npm install
    call npm run build
    if errorlevel 1 (
        popd
        echo [QuantLoom] ERROR: Frontend production build failed.
        exit /b 1
    )
    popd
)

echo [QuantLoom] Starting Decision OS at http://127.0.0.1:8000 ...
start "" cmd /c "timeout /t 2 /nobreak >nul & start "" http://127.0.0.1:8000"
".venv\Scripts\python.exe" -m uvicorn app:app --host 127.0.0.1 --port 8000
exit /b %errorlevel%
