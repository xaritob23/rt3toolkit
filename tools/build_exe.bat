@echo off
rem Build a single-file rt3kit.exe with PyInstaller (Windows only).
rem ASCII-only + CRLF on purpose.
setlocal
cd /d "%~dp0.."

where python >nul 2>nul
if errorlevel 1 goto nopython

echo [1/3] Installing PyInstaller...
python -m pip install --upgrade pyinstaller
if errorlevel 1 goto failed

echo [2/3] Building rt3kit.exe...
python -m PyInstaller --noconfirm --onefile --name rt3kit --add-data "rt3kit\webui;rt3kit\webui" --paths . tools\entry.py
if errorlevel 1 goto failed

echo [3/3] Done: dist\rt3kit.exe
echo Run it as administrator.
pause
exit /b 0

:nopython
echo.
echo Python 3.9 or newer was not found.
echo Install it from https://www.python.org/downloads/windows/
pause
exit /b 1

:failed
echo.
echo Build failed. See messages above.
pause
exit /b 1
