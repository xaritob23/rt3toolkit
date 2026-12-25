@echo off
rem Launch RT3 Toolkit as administrator (rights are needed to read the
rem memory of the running game). ASCII-only + CRLF on purpose.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process -FilePath '%~dp0start.bat' -Verb RunAs"
if errorlevel 1 goto failed
exit /b 0

:failed
echo.
echo Could not start RT3 Toolkit as administrator.
echo Right-click start.bat and choose "Run as administrator".
pause
exit /b 1
