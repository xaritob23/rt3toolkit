@echo off
rem Сборка одного исполняемого файла rt3kit.exe (Windows).
chcp 65001 >nul
cd /d "%~dp0.."

where python >nul 2>nul
if errorlevel 1 (
  echo Python не найден. Установите Python 3.9+ и повторите.
  pause
  exit /b 1
)

echo [1/3] Устанавливаю PyInstaller...
python -m pip install --upgrade pyinstaller
if errorlevel 1 goto fail

echo [2/3] Собираю rt3kit.exe...
python -m PyInstaller --noconfirm --onefile --name rt3kit ^
  --add-data "rt3kit\webui;rt3kit\webui" --paths . tools\entry.py
if errorlevel 1 goto fail

echo [3/3] Готово: dist\rt3kit.exe
echo Запускать от имени администратора.
pause
exit /b 0

:fail
echo.
echo Сборка не удалась. Смотрите сообщения выше.
pause
exit /b 1
