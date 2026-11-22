@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (where python >nul 2>nul && set "PY=python")
if not defined PY goto nopython
%PY% launch.py %*
if errorlevel 1 pause
exit /b

:nopython
echo.
echo 没有找到 Python。请先安装 Python 3.10 或更高版本：https://www.python.org/downloads/
echo 安装时请勾选 "Add python.exe to PATH"，装好后再双击本文件。
echo.
pause
