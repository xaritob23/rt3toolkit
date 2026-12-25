@echo off
rem RT3 Toolkit — запуск с правами администратора (нужны для чтения памяти игры).
chcp 65001 >nul
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process -FilePath '%~dp0start.bat' -Verb RunAs"
