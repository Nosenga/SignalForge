@echo off
rem Starts SignalForge and opens its dashboard. Ctrl+C stops it.
title SignalForge
cd /d "%~dp0"
if not exist "backend\venv\Scripts\python.exe" (
  echo backend\venv is missing. Follow the Setup steps in README.md first.
  pause
  exit /b 1
)
"backend\venv\Scripts\python.exe" start_signalforge.py
if errorlevel 1 pause
