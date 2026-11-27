@echo off
rem YuanDai: create desktop / Start menu shortcut. ASCII only on purpose; messages come from launch.py.
cd /d "%~dp0"
chcp 65001 >nul
set "PY="
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
if not defined PY (
  where py >nul 2>nul && set "PY=py -3"
)
if not defined PY (
  where python >nul 2>nul && set "PY=python"
)
if not defined PY (
  echo [YuanDai] Python not found. Run the start .bat once first.
  goto end
)
echo [YuanDai] using %PY%
%PY% launch.py --setup-desktop
echo.
echo [YuanDai] exit code %errorlevel%
:end
echo.
pause
