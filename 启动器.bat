@echo off
setlocal
cd /d "%~dp0"
chcp 936 >nul

rem 有 exe 就直接开 exe（Qt 版）；没有就用 python 跑 Qt 源码
if exist "%~dp0MorningLauncher.exe" (
    start "" "%~dp0MorningLauncher.exe"
    exit /b 0
)

set "PY="
where pythonw >nul 2>nul
if errorlevel 1 (
    where python >nul 2>nul
    if not errorlevel 1 set "PY=python"
) else (
    set "PY=pythonw"
)

if not defined PY (
    echo [错误] 没检测到 Python，也没有 MorningLauncher.exe。
    echo        先双击 打包exe.bat 打包，或装 Python 3.9+ 后重试。
    echo        下载地址：https://www.python.org/downloads/
    pause
    exit /b 1
)

start "" %PY% "%~dp0uiqt\app.py"
exit /b 0