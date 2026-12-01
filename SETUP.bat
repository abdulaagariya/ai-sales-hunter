@echo off
setlocal EnableExtensions
title AI Sales Hunter - First-time setup
cd /d "%~dp0"
echo.
echo  First-time setup (no administrator rights needed). This installs packages into this
echo  folder only: Python packages (~90 MB in .venv) and dashboard packages (~105 MB).
echo.

where python >nul 2>&1
if errorlevel 1 (
  echo  [!] Python 3.10+ is required: https://www.python.org/downloads/ ^(tick "Add to PATH"^).
  pause
  exit /b 1
)
where npm >nul 2>&1
if errorlevel 1 (
  echo  [!] Node.js 18+ is required: https://nodejs.org/
  pause
  exit /b 1
)

echo  [1/3] Python environment...
if not exist ".venv\Scripts\python.exe" python -m venv .venv || goto failed
".venv\Scripts\python.exe" -m pip install --upgrade pip -q || goto failed
".venv\Scripts\python.exe" -m pip install -r requirements-dev.txt -q || goto failed

echo  [2/3] Dashboard packages...
pushd frontend
call npm ci --no-fund --no-audit || (popd & goto failed)
popd

echo  [3/3] Checking the local AI...
if exist "%LOCALAPPDATA%\Programs\Ollama\ollama.exe" (
  echo        Ollama is installed.
  echo        Models present:
  "%LOCALAPPDATA%\Programs\Ollama\ollama.exe" list
  echo        If qwen3:8b is missing, run:  ollama pull qwen3:8b   (about 5.2 GB^)
  echo        On a weaker PC choose qwen2.5:3b in Settings and run:  ollama pull qwen2.5:3b   (1.9 GB^)
) else (
  echo        Ollama is not installed. Optional but recommended: https://ollama.com/download
  echo        Without it, messages are written from your templates only.
)

echo.
echo  Setup complete. Start the system with START.bat
echo  On the first visit you will create the administrator account.
pause
exit /b 0

:failed
echo.
echo  [!] Setup failed. Read the messages above, fix the problem and run this file again.
pause
exit /b 1
