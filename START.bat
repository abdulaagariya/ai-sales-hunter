@echo off
setlocal EnableExtensions
title AI Sales Hunter - Starting
cd /d "%~dp0"

echo.
echo  =====================================================
echo    AI SALES HUNTER
echo  =====================================================
echo.

rem ---------------------------------------------------------------- 0. installation check
if not exist ".venv\Scripts\python.exe" (
  echo  [!] The Python environment is missing. Run SETUP.bat first.
  pause
  exit /b 1
)
if not exist "frontend\node_modules" (
  echo  [!] The dashboard packages are missing. Run SETUP.bat first.
  pause
  exit /b 1
)
where curl.exe >nul 2>&1
if errorlevel 1 (
  echo  [!] curl.exe was not found. It is part of Windows 10/11 - please update Windows.
  pause
  exit /b 1
)

rem ---------------------------------------------------------------- 1. local AI (Ollama)
echo  [1/3] Local AI (Ollama)...
curl.exe -s -o nul -m 2 http://127.0.0.1:11434/api/version
if not errorlevel 1 (
  echo        already running.
  goto ai_done
)
set "OLLAMA_EXE=%LOCALAPPDATA%\Programs\Ollama\ollama.exe"
if not exist "%OLLAMA_EXE%" (
  echo        [!] Ollama is not installed. The system works, but AI writing uses templates.
  goto ai_done
)
rem Start the AI service directly: more reliable after a restart than waiting for the tray app.
start "Ollama local AI (keep this window open)" /min "%OLLAMA_EXE%" serve
echo        starting, please wait (up to 60 seconds)...
for /l %%i in (1,1,60) do (
  curl.exe -s -o nul -m 2 http://127.0.0.1:11434/api/version && goto ai_ready
  timeout /t 1 /nobreak >nul
)
echo        [!] Ollama did not start in time. The system will still work; AI features
echo            will use templates until Ollama is running (open "Ollama" from the Start menu).
goto ai_done
:ai_ready
echo        ready.
:ai_done

rem ---------------------------------------------------------------- 2. backend (FastAPI)
echo  [2/3] Backend API (port 8000)...
curl.exe -s -o nul -m 2 http://127.0.0.1:8000/api/health
if not errorlevel 1 (
  echo        already running.
  goto backend_ready
)
start "AI Sales Hunter Backend (keep this window open)" /min cmd /k "cd /d "%~dp0backend" && "%~dp0.venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8000"
for /l %%i in (1,1,60) do (
  curl.exe -s -o nul -m 2 http://127.0.0.1:8000/api/health && goto backend_ready
  timeout /t 1 /nobreak >nul
)
echo        [!] The backend did not start. Look at the "AI Sales Hunter Backend" window for the error.
pause
exit /b 1
:backend_ready
echo        ready.

rem ---------------------------------------------------------------- 3. dashboard (React)
echo  [3/3] Dashboard (port 5173)...
curl.exe -s -o nul -m 2 http://127.0.0.1:5173/
if not errorlevel 1 (
  echo        already running.
  goto frontend_ready
)
start "AI Sales Hunter Dashboard (keep this window open)" /min cmd /k "cd /d "%~dp0frontend" && npm run dev"
for /l %%i in (1,1,60) do (
  curl.exe -s -o nul -m 2 http://127.0.0.1:5173/ && goto frontend_ready
  timeout /t 1 /nobreak >nul
)
echo        [!] The dashboard did not start. Look at the "AI Sales Hunter Dashboard" window.
pause
exit /b 1
:frontend_ready
echo        ready.

echo.
echo  Opening http://localhost:5173  (API documentation: http://localhost:8000/docs)
start "" "http://localhost:5173"
echo  To stop everything later, run STOP.bat
echo.
timeout /t 5 >nul
exit /b 0
