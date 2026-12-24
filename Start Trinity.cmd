@echo off
setlocal
rem Hindi text in logs and messages
set PYTHONUTF8=1
rem Starts Trinity: the tray icon near the clock, the floating orb and the Trinity window.
rem   Start Trinity.cmd            start (the first time, her window asks for your AI key)
rem   Start Trinity.cmd --setup    change your AI, keys and extras
rem   Start Trinity.cmd --no-start setup and checks only
rem This window says what is wrong if Trinity can't start, and stays open so you can read it.
title Trinity
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo [X] Trinity isn't installed in this folder yet: the .venv folder is missing.
  echo.
  echo     Install it with uv ^(https://docs.astral.sh/uv/^), in this folder:
  echo       uv sync --extra desktop --extra trinity-desktop --extra browser
  echo       cd frontend
  echo       npx -y npm@11.19.0 install
  echo.
  pause
  exit /b 1
)

".venv\Scripts\python.exe" -m trinity.launcher %*
if errorlevel 1 (
  echo.
  pause
  exit /b 1
)
rem Started: leave the message up for a moment, then close.
timeout /t 6 >nul
exit /b 0
