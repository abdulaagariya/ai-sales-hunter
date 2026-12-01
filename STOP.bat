@echo off
setlocal EnableExtensions
title AI Sales Hunter - Stopping
echo.
echo  Stopping the dashboard (5173) and backend (8000)...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "foreach ($p in 5173, 8000) { Get-NetTCPConnection -LocalPort $p -State Listen -ErrorAction SilentlyContinue | ForEach-Object { try { Stop-Process -Id $_.OwningProcess -Force -ErrorAction Stop; Write-Host ('  stopped port ' + $p) } catch {} } }"
echo  Done. Ollama (local AI) keeps running in the background; quit it from its tray icon if needed.
timeout /t 3 >nul
exit /b 0
