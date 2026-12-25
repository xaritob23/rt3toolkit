@echo off
rem RT3 Toolkit — обычный запуск. Открывает интерфейс в браузере.
chcp 65001 >nul
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 goto nopython

python -c "import sys" >nul 2>nul
if errorlevel 1 goto nopython

echo Запускаю RT3 Toolkit...
python -m rt3kit web %*
if errorlevel 1 pause
exit /b 0

:nopython
echo.
echo Python не найден.
echo.
echo 1. Скачайте Python 3.12 с https://www.python.org/downloads/windows/
echo 2. При установке поставьте галочку "Add python.exe to PATH"
echo 3. Закройте это окно и снова запустите start.bat
echo.
echo Если Python уже стоит, попробуйте команду: py -3 -m rt3kit web
echo Подробная инструкция: docs\INSTALL.md
echo.
pause
exit /b 1
