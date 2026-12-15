@echo off
setlocal
cd /d "%~dp0"
title windroida dns - Setup

rem ---- find a REAL python (skip the Microsoft Store stub) that has tkinter + venv
set "PY="
for %%C in ("py -3" "python" "python3" "%LOCALAPPDATA%\Programs\Python\Python312\python.exe") do (
  if not defined PY (
    %%~C -c "import tkinter,venv,sys;sys.exit(0 if sys.version_info>=(3,8) else 1)" >nul 2>nul && set "PY=%%~C"
  )
)

if not defined PY (
  echo Python not found. Downloading Python 3.12 ...
  powershell -NoProfile -ExecutionPolicy Bypass -Command "[Net.ServicePointManager]::SecurityProtocol='Tls12'; Invoke-WebRequest 'https://www.python.org/ftp/python/3.12.8/python-3.12.8-amd64.exe' -OutFile '%TEMP%\py312.exe'"
  if not exist "%TEMP%\py312.exe" goto :nopython
  echo Installing Python ...
  "%TEMP%\py312.exe" /quiet InstallAllUsers=0 PrependPath=1 Include_tcltk=1 Include_launcher=0 Include_test=0
  set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
  if not exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" goto :nopython
)

if not exist ".venv\Scripts\python.exe" (
  echo Creating environment ...
  %PY% -m venv .venv
  if errorlevel 1 goto :fail
)

if not exist ".venv\.ok2" (
  echo Installing requirements ...
  ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
  if errorlevel 1 goto :fail
  echo ok> ".venv\.ok2"
)

if exist error.log del error.log
start "" ".venv\Scripts\pythonw.exe" app.py
exit /b 0

:nopython
echo.
echo Could not get Python. Install Python 3.12 from python.org (tick "Add to PATH" and keep tcl/tk), then run start.bat again.
pause
exit /b 1

:fail
echo.
echo Setup failed (see messages above). If pip cannot download, turn on a VPN/proxy and run start.bat again.
pause
exit /b 1
