@echo off
cd /d "%~dp0"
set "PY=python"
if exist "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
"%PY%" make_clips.py %*
if exist "%~dp0output" start "" "%~dp0output"
pause
