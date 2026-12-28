@echo off
setlocal
cd /d "%~dp0"

echo ==================================================
echo   LumenX Commerce Studio - Windows Local Launcher
echo ==================================================

REM 1. Check Python
set "PY_CMD="
where python >nul 2>nul && set "PY_CMD=python"
if not defined PY_CMD (
    where py >nul 2>nul && set "PY_CMD=py -3"
)
if not defined PY_CMD (
    echo [ERROR] Python 3.11+ was not found on PATH.
    echo Please install Python from https://www.python.org/downloads/ and check "Add python.exe to PATH".
    pause
    exit /b 1
)

REM 2. Check Node / npm.cmd (avoids PowerShell ExecutionPolicy blocks)
where node >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Node.js 20+ was not found on PATH.
    echo Please install Node.js LTS from https://nodejs.org/
    pause
    exit /b 1
)

REM 3. Check FFmpeg (warn only, app still starts)
where ffmpeg >nul 2>nul
if errorlevel 1 (
    echo [WARN] FFmpeg was not found on PATH. Video storyboard MP4 export will be unavailable until installed.
    echo        Install via: winget install Gyan.FFmpeg
)

REM 4. Create .env from example if missing
if not exist ".env" (
    if exist ".env.example" (
        copy ".env.example" ".env" >nul
        echo [SETUP] Created .env from .env.example. Add NEW_BI_API_KEY in .env if you want cloud generation.
    )
)

REM 5. Create Python venv and install backend deps if missing
if not exist ".venv\Scripts\python.exe" (
    echo [SETUP] Creating Python virtual environment in .venv ...
    %PY_CMD% -m venv .venv
    if errorlevel 1 (
        echo [ERROR] Failed to create .venv.
        pause
        exit /b 1
    )
)

".venv\Scripts\python.exe" -c "import fastapi, uvicorn, PIL, httpx" >nul 2>nul
if errorlevel 1 (
    echo [SETUP] Installing Python backend dependencies ...
    ".venv\Scripts\python.exe" -m pip install -r requirements-docker.txt pillow pytest httpx
    if errorlevel 1 (
        echo [ERROR] Python dependency installation failed.
        pause
        exit /b 1
    )
)

REM 6. Install frontend deps if missing
if not exist "frontend\node_modules" (
    echo [SETUP] Installing frontend dependencies via npm.cmd ...
    pushd frontend
    call npm.cmd install
    if errorlevel 1 (
        popd
        echo [ERROR] npm.cmd install failed.
        pause
        exit /b 1
    )
    popd
)

REM 7. Launch backend and frontend in separate CMD windows
echo [START] Starting FastAPI backend on http://127.0.0.1:17177 ...
start "LumenX Backend (17177)" /D "%~dp0" cmd /k .venv\Scripts\python.exe -m uvicorn src.apps.comic_gen.api:app --host 127.0.0.1 --port 17177 --reload

echo [START] Starting Next.js frontend on http://127.0.0.1:3008 ...
start "LumenX Frontend (3008)" /D "%~dp0frontend" cmd /k npm.cmd run dev

echo [WAIT] Waiting 4 seconds before opening browser ...
timeout /t 4 /nobreak >nul
start "" "http://127.0.0.1:3008/#/commerce"

echo.
echo Both services are starting in separate windows.
echo Close those two windows to stop the local app.
endlocal
