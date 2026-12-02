@echo off
setlocal EnableExtensions
title UIMS - Stop
cd /d "%~dp0"

set "PORT=8000"

echo ============================================================
echo   UIMS  -  stopping everything
echo ============================================================
echo.

call :killPort %PORT%

rem The console window started by start.bat outlives a killed listener - close it too.
for /f "tokens=2" %%t in ('tasklist /fi "WINDOWTITLE eq UIMS Server*" /fo table /nh 2^>nul ^| findstr /R /C:"^cmd" ') do (
  taskkill /F /T /PID %%t >nul 2>&1
)

echo.
echo ============================================================
echo   DONE
echo ------------------------------------------------------------
call :isListening %PORT%
if "%LISTENING%"=="1" (echo   UIMS : still up on %PORT% - see the error above) else (echo   UIMS : stopped)
echo ============================================================
echo.
ping -n 4 127.0.0.1 >nul
exit /b 0

:killPort
set "FOUND=0"
for /f "tokens=5" %%p in ('netstat -ano ^| findstr /R /C:":%~1 .*LISTENING"') do (
  set "FOUND=1"
  taskkill /F /T /PID %%p >nul 2>&1
  if not errorlevel 1 echo   - stopped process %%p listening on port %~1
)
if "%FOUND%"=="0" echo   - nothing was listening on port %~1
exit /b 0

:isListening
set "LISTENING=0"
for /f "tokens=5" %%p in ('netstat -ano ^| findstr /R /C:":%~1 .*LISTENING"') do set "LISTENING=1"
exit /b 0
