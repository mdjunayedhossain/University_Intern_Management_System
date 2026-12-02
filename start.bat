@echo off
setlocal EnableExtensions
title UIMS - Start
cd /d "%~dp0"

set "PORT=8000"
set "URL=http://127.0.0.1:%PORT%"
set "PY=python"
if exist "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python313\python.exe"

echo ============================================================
echo   UIMS  -  one-click development start
echo ============================================================
echo.

"%PY%" -c "import django" >nul 2>&1
if errorlevel 1 (
  echo [X] Python with Django was not found. Install Python 3.13 with Django 5.2 and run this file again.
  goto :fail
)

if not exist ".env" (
  echo [*] First run: creating .env from .env.example ...
  copy /y ".env.example" ".env" >nul
)

echo [*] Applying database migrations ...
"%PY%" manage.py migrate --noinput
if errorlevel 1 (
  echo [X] Migrations failed. Fix the error above and try again.
  goto :fail
)

"%PY%" -c "import os,django;os.environ.setdefault('DJANGO_SETTINGS_MODULE','config.settings');django.setup();from apps.accounts.models import User;raise SystemExit(0 if User.objects.exists() else 1)" >nul 2>&1
if errorlevel 1 (
  echo [*] Empty database: loading demo data ...
  "%PY%" manage.py seed_demo
)

call :isListening %PORT%
if "%LISTENING%"=="1" (
  echo [i] Something is already listening on port %PORT% - reusing it.
) else (
  echo [*] Starting UIMS on %URL% ...
  start "UIMS Server" /D "%~dp0" cmd /k ""%PY%" manage.py runserver 127.0.0.1:%PORT%"
)

echo.
echo [*] Waiting for the server to answer...
set /a tries=0
:wait
set /a tries+=1
call :isListening %PORT%
if "%LISTENING%"=="0" (
  if %tries% GEQ 60 goto :timeout
  ping -n 3 127.0.0.1 >nul
  goto :wait
)

echo.
echo ============================================================
echo   READY
echo ------------------------------------------------------------
echo   UIMS      : %URL%
echo   Demo users: admin, usv.rahman, csv.nova, student1 ... student6
echo   Password  : see DEMO_PASSWORD in apps\core\management\commands\seed_demo.py
echo ------------------------------------------------------------
echo   Stop everything with stop.bat
echo ============================================================
echo.
start "" "%URL%"
goto :eof

:timeout
echo.
echo [X] The server did not come up in time. Check the "UIMS Server" window for the error.
goto :fail

:fail
echo.
pause
exit /b 1

:isListening
set "LISTENING=0"
for /f "tokens=5" %%p in ('netstat -ano ^| findstr /R /C:":%~1 .*LISTENING"') do set "LISTENING=1"
exit /b 0
