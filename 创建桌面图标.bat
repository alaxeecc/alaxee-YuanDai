@echo off
chcp 65001 >nul
rem 双击这个：装好远黛需要的组件，在桌面和“开始”菜单放一个“远黛”图标，以后双击图标就打开桌面版（没有黑窗口）。
call "%~dp0启动远黛.bat" --setup-desktop
if not errorlevel 1 pause
