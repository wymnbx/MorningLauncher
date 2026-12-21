@echo off
cd /d "%~dp0.."
set PY=C:\Users\Administrator\AppData\Local\Programs\Python\Python315\python.exe
"%PY%" uiqt\app.py
if errorlevel 1 pause
