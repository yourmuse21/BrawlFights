@echo off
cd /d "%~dp0"
if not exist ".env" (
  echo Не найден .env. Скопируй .env.example в .env и заполни настройки.
  pause
  exit /b 1
)
if not exist "venv\Scripts\python.exe" (
  py -3.11 -m venv venv
  if errorlevel 1 goto error
  venv\Scripts\python.exe -m pip install --upgrade pip
  venv\Scripts\python.exe -m pip install -r requirements.txt
  if errorlevel 1 goto error
)
venv\Scripts\python.exe -m compileall -q .
if errorlevel 1 goto error
venv\Scripts\python.exe main.py
if errorlevel 1 goto error
exit /b 0
:error
echo Ошибка запуска. Проверь Python, PostgreSQL и .env.
pause
