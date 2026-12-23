@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist "python\pythonw.exe" (
  echo 请先把整个压缩包解压出来，再双击里面的 start.bat
  echo Please extract the whole zip first, then double-click start.bat
  pause
  exit /b 1
)
start "" "python\pythonw.exe" "app\main.py" %*
