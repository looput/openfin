@echo off
chcp 65001 >nul
cd /d %~dp0
title OpenFin

where python >nul 2>nul
if errorlevel 1 (
  echo [OpenFin] 未检测到 Python。
  echo 请先安装 Python 3.11.5 或更高版本: https://www.python.org/downloads/
  echo 安装时务必勾选 "Add python.exe to PATH"，装完再双击本文件。
  pause
  exit /b 1
)

python -c "import sys; sys.exit(0 if sys.version_info >= (3, 11, 5) else 1)" >nul 2>nul
if errorlevel 1 (
  echo [OpenFin] 需要 Python 3.11.5 或更高版本（AKShare 依赖的最低版本）。
  python -V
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

where npm >nul 2>nul
if errorlevel 1 (
  echo [OpenFin] 未检测到 Node.js / npm，前端构建需要 Node.js 18 或更高版本。
  echo 请先安装 Node.js: https://nodejs.org/
  pause
  exit /b 1
)

if not exist backend\dist\index.html (
  echo [OpenFin] 首次运行：安装前端依赖并构建...
  pushd frontend
  call npm ci
  if errorlevel 1 (
    popd
    echo [OpenFin] 前端依赖安装失败，请检查网络后重新双击本文件。
    pause
    exit /b 1
  )
  call npm run build
  popd
  if errorlevel 1 (
    echo [OpenFin] 前端构建失败，请查看上方错误信息。
    pause
    exit /b 1
  )
)

if not defined PORT set PORT=8000
echo [OpenFin] 启动中，浏览器将打开 http://127.0.0.1:%PORT%
echo [OpenFin] 关闭本窗口即停止服务。
start "" http://127.0.0.1:%PORT%
python -m backend.server
pause
