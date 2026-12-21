@echo off
setlocal
cd /d "%~dp0"
title ML 打包 exe
chcp 936 >nul

echo.
echo ============ ML Morning Launcher 打包 ============
echo.

call :main
echo.
echo 打包流程结束，按任意键关闭窗口。
pause >nul
exit /b 0

:main
set "PY="
where py >nul 2>nul
if not errorlevel 1 set "PY=py -3"
if not defined PY (
    where python >nul 2>nul
    if not errorlevel 1 set "PY=python"
)
if not defined PY (
    echo [错误] 没有找到 Python。
    echo        安装 Python 3.9+ 时请勾选 "Add Python to PATH"。
    echo        下载地址：https://www.python.org/downloads/
    exit /b 1
)

%PY% "打包exe.py"
if errorlevel 1 (
    echo.
    echo [失败] 打包没有成功。
    echo        完整原因在 build.log，把它发出来即可定位。
    echo        如果日志里是 Permission denied / Access is denied，
    echo        先关掉正在运行的 MorningLauncher.exe 再试。
    exit /b 1
)
exit /b 0
