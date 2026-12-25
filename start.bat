@echo off
rem RT3 Toolkit launcher.
rem This file is intentionally ASCII-only with CRLF line endings:
rem cmd.exe reads batch files in the console code page, so Cyrillic/UTF-8
rem text breaks them ("'<word>' is not recognized as an internal command").
setlocal
cd /d "%~dp0"

set "PY="

where python >nul 2>nul
if not errorlevel 1 set "PY=python"
if defined PY goto found

py -3 -c "import sys" >nul 2>nul
if not errorlevel 1 set "PY=py -3"
if defined PY goto found

if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
if defined PY goto found

python3 -c "import sys" >nul 2>nul
if not errorlevel 1 set "PY=python3"
if defined PY goto found

goto nopython

:found
%PY% -c "import sys" >nul 2>nul
if errorlevel 1 goto nopython

echo Starting RT3 Toolkit with: %PY%
%PY% -m rt3kit web %*
if errorlevel 1 goto failed
exit /b 0

:failed
echo.
echo RT3 Toolkit stopped with an error.
echo Read docs\INSTALL.md for troubleshooting.
pause
exit /b 1

:nopython
echo.
echo Python 3.9 or newer was not found on this computer.
echo.
echo   1. Download Python from https://www.python.org/downloads/windows/
echo   2. During setup tick "Add python.exe to PATH"
echo   3. Run start.bat again
echo.
echo If Python is already installed, try this command in cmd:
echo     py -3 -m rt3kit web
echo.
echo Russian instructions: docs\INSTALL.md
echo.
pause
exit /b 1
