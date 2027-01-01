@echo off
rem Starts SignalForge and opens its dashboard. Ctrl+C stops it.
title SignalForge
cd /d "%~dp0"
if not exist "venv\Scripts\python.exe" (
  echo The venv folder is missing. Follow the Setup steps in README.md first.
  pause
  exit /b 1
)
"venv\Scripts\python.exe" start_signalforge.py
pause
