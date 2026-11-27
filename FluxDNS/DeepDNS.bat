@echo off
chcp 65001 >nul
cd /d "%~dp0"
title DeepDNS

set "PY="
py -3 -c "import tkinter" >nul 2>nul
if not errorlevel 1 set "PY=py -3"
if not defined PY (
    python -c "import tkinter" >nul 2>nul
    if not errorlevel 1 set "PY=python"
)
if not defined PY (
    echo Python не найден. Устанавливаю через winget...
    winget install -e --id Python.Python.3.12 --accept-source-agreements --accept-package-agreements
    echo.
    echo Готово. Закройте это окно и запустите DeepDNS.bat ещё раз.
    pause
    exit /b
)

if not exist ".venv\Scripts\pythonw.exe" (
    echo Первый запуск: скачиваю нужные компоненты...
    %PY% -m venv .venv || goto :fail
    ".venv\Scripts\python.exe" -m pip install --quiet --upgrade pip
    ".venv\Scripts\python.exe" -m pip install --quiet -r requirements.txt || goto :fail
)
start "" ".venv\Scripts\pythonw.exe" deepdns.py
exit /b

:fail
echo.
echo Не удалось установить компоненты. Проверьте интернет и запустите файл снова.
rmdir /s /q .venv 2>nul
pause
