@echo off
chcp 65001 >nul
cd /d "%~dp0"
title 远黛

call :find_python
if defined PYEXE goto run

echo.
echo 没有找到可用的 Python（需要 3.10 或更高版本）。
echo 已经找过：py、python、python3 命令，以及 python.org、Anaconda/Miniconda、uv、pyenv、Scoop 的常见安装位置。
echo 如果你确定装过 Python，可能是装在别的地方，或者是某个软件自带的（例如 ComfyUI 自带的 Python，不适合给远黛用）。
where winget >nul 2>nul
if errorlevel 1 goto manual
echo.
choice /c YN /m "要现在自动安装 Python 3.13 吗？按 Y 安装，按 N 取消"
if errorlevel 2 goto manual
echo.
echo 正在安装 Python，大约需要 1 到 3 分钟，请稍等……
winget install --exact --id Python.Python.3.13 --scope user --accept-package-agreements --accept-source-agreements
call :find_python
if defined PYEXE goto run
echo.
echo 安装似乎没有完成。请关闭这个窗口，再双击一次“启动远黛.bat”。
echo 如果还是不行，请手动安装：https://www.python.org/downloads/
pause
exit /b 1

:manual
echo.
echo 请手动安装 Python：https://www.python.org/downloads/
echo 安装时请勾选 "Add python.exe to PATH"，装好后再双击“启动远黛.bat”。
start "" https://www.python.org/downloads/
pause
exit /b 1

:run
"%PYEXE%" %PYARGS% launch.py %*
if errorlevel 1 pause
exit /b

rem ---- 依次尝试可能的 Python，只用真能运行且版本不低于 3.10 的那个 ----
:find_python
set "PYEXE="
set "PYARGS="
call :try py -3
if defined PYEXE exit /b 0
call :try python
if defined PYEXE exit /b 0
call :try python3
if defined PYEXE exit /b 0
rem python.org 安装、新版 Python 安装管理器、C 盘根目录
for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*" "%ProgramFiles%\Python3*" "%LOCALAPPDATA%\Python\pythoncore-3*" "C:\Python3*") do (
  if not defined PYEXE if exist "%%~D\python.exe" call :try "%%~D\python.exe"
)
if defined PYEXE exit /b 0
rem Anaconda / Miniconda
for /d %%D in ("%USERPROFILE%\miniconda3" "%USERPROFILE%\anaconda3" "%LOCALAPPDATA%\miniconda3" "%LOCALAPPDATA%\anaconda3" "%ProgramData%\miniconda3" "%ProgramData%\anaconda3") do (
  if not defined PYEXE if exist "%%~D\python.exe" call :try "%%~D\python.exe"
)
if defined PYEXE exit /b 0
rem uv、pyenv-win、Scoop
for /d %%D in ("%APPDATA%\uv\python\cpython-3*" "%USERPROFILE%\.pyenv\pyenv-win\versions\3*" "%USERPROFILE%\scoop\apps\python\current") do (
  if not defined PYEXE if exist "%%~D\python.exe" call :try "%%~D\python.exe"
)
exit /b 0

:try
"%~1" %2 -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>nul
if errorlevel 1 exit /b 1
set "PYEXE=%~1"
set "PYARGS=%~2"
exit /b 0
