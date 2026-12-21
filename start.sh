#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

echo "===================================================="
echo "  3D 智能电子衣柜 (AI Wardrobe 3D) 一键启动"
echo "===================================================="

if [ ! -f ".env" ] && [ -f ".env.example" ]; then
  cp .env.example .env
  echo "[初始化] 已自动生成 .env 配置文件"
fi

if [ -f ".env" ]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi

PORT="${PORT:-8000}"

if [ ! -x ".venv/bin/python" ]; then
  echo "[首次运行] 正在创建虚拟环境并安装依赖..."
  python3 -m venv .venv
  .venv/bin/python -m pip install --upgrade pip -q
  .venv/bin/python -m pip install -r backend/requirements.txt
fi

echo "[启动中] 后端地址: http://0.0.0.0:${PORT}"
cd "$ROOT_DIR/backend"
exec "$ROOT_DIR/.venv/bin/python" -m uvicorn app.main:app --host 0.0.0.0 --port "$PORT"
