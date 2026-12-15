@echo off
cd /d "%~dp0"
set "PY=python"
if exist "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
"%PY%" url_to_clip.py %*
if exist "%~dp0output_url" start "" "%~dp0output_url"
pause
