@echo off
cd /d "%~dp0"
set "PY=python"
if exist "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
if not exist images_cache\G050384 mkdir images_cache\G050384
copy /y tests\G050384\*.png images_cache\G050384\ > nul
"%PY%" url_to_clip.py tests\G050384.html
if exist "%~dp0output_url" start "" "%~dp0output_url"
pause
