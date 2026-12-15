@echo off
cd /d "%~dp0"
title TNC Shorts Maker Server
set "PY=python"
if exist "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
"%PY%" clip_server.py
pause
