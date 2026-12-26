#!/usr/bin/env sh
# OpenFin 一键启动（macOS / Linux）。
# 首次运行会创建虚拟环境、安装 Python 依赖、构建前端，然后在 8000 端口启动服务。
set -eu
cd "$(dirname "$0")"

PY=python3
if ! command -v "$PY" >/dev/null 2>&1; then
  echo "[OpenFin] 未检测到 python3，请先安装 Python 3.11.5 或更高版本：https://www.python.org/downloads/"
  exit 1
fi
if ! "$PY" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11, 5) else 1)'; then
  echo "[OpenFin] 需要 Python 3.11.5 或更高版本（AKShare 依赖的最低版本），当前为 $("$PY" -V 2>&1)。"
  exit 1
fi

if [ ! -d .venv ]; then
  echo "[OpenFin] 首次运行：创建虚拟环境..."
  "$PY" -m venv .venv
fi
# shellcheck disable=SC1091
. .venv/bin/activate

if [ ! -f .venv/.deps-installed ] || [ requirements.txt -nt .venv/.deps-installed ]; then
  echo "[OpenFin] 安装依赖（akshare / rapidocr 较大，可能需要几分钟）..."
  python -m pip install --upgrade pip
  python -m pip install -r requirements.txt
  touch .venv/.deps-installed
fi

if [ ! -f backend/dist/index.html ]; then
  if ! command -v npm >/dev/null 2>&1; then
    echo "[OpenFin] 未检测到 Node.js / npm，前端构建需要 Node.js 18 或更高版本：https://nodejs.org/"
    exit 1
  fi
  echo "[OpenFin] 首次运行：安装前端依赖并构建..."
  (cd frontend && npm ci && npm run build)
fi

PORT="${PORT:-8000}"
open_browser() {
  sleep 2
  url="http://127.0.0.1:$PORT"
  if command -v xdg-open >/dev/null 2>&1; then
    xdg-open "$url" >/dev/null 2>&1 || true
  elif command -v open >/dev/null 2>&1; then
    open "$url" >/dev/null 2>&1 || true
  fi
}
open_browser &

echo "[OpenFin] 启动中：http://127.0.0.1:$PORT （Ctrl+C 停止）"
exec python -m backend.server
