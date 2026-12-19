@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

set "PYTHONUTF8=1"
set "RUNNER="
where py >nul 2>nul && set "RUNNER=py -3"
if not defined RUNNER where python >nul 2>nul && set "RUNNER=python"
if not defined RUNNER (
  echo Python을 찾지 못했습니다. Python 3.12 이상을 설치한 뒤 다시 실행하세요.
  echo https://www.python.org/downloads/windows/
  pause
  exit /b 1
)

%RUNNER% -B scripts\run_report.py %*
set "CODE=%ERRORLEVEL%"
echo.
pause
exit /b %CODE%
