@echo off
chcp 65001 >nul
cd /d %~dp0
title OpenFin

where python >nul 2>nul
if errorlevel 1 (
  echo [OpenFin] 未检测到 Python。
  echo 请先安装 Python 3.11 或更高版本: https://www.python.org/downloads/
  echo 安装时务必勾选 "Add python.exe to PATH"，装完再双击本文件。
  pause
  exit /b 1
)

if not exist .venv (
  echo [OpenFin] 首次运行：创建虚拟环境...
  python -m venv .venv
)

call .venv\Scripts\activate.bat

if not exist .venv\.deps-installed (
  echo [OpenFin] 首次运行：安装依赖（akshare / rapidocr 较大，可能需要几分钟）...
  python -m pip install --upgrade pip
  python -m pip install -r requirements.txt
  if errorlevel 1 (
    echo [OpenFin] 依赖安装失败，请检查网络后重新双击本文件。
    pause
    exit /b 1
  )
  echo done > .venv\.deps-installed
)

set PORT=8000
echo [OpenFin] 启动中，浏览器将打开 http://127.0.0.1:8000
echo [OpenFin] 关闭本窗口即停止服务。
start "" http://127.0.0.1:8000
python -m backend.server
pause
