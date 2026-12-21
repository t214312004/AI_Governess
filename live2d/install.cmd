@echo off
setlocal
set "PY=%~dp0..\ai_voice_assistant\venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python.exe"
"%PY%" -I -B -X utf8 "%~dp0install.py" %*
if errorlevel 1 (
  echo See live2d\README.md. The app can still use state images.
  exit /b 1
)
exit /b 0
